package io.github.liveoveryu.eval;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.util.*;
import java.util.regex.*;
import org.springframework.core.io.ClassPathResource;
import org.springframework.stereotype.Component;

/** Read-only evidence shared by the archive browser and the model's tools. */
@Component
class ReplayArchive {
    record Ref(int seed, String seat, int step) {}
    record Source(Ref ref, String text) {}
    record Branch(String move, JsonNode view, String raw, int tokens) {}
    record Document(Source source, String direction, Map<String, Integer> terms) {}
    record Result(String tool, int matches, List<Source> sources, Object data) {}
    private final Map<Ref, Map<String, Branch>> steps = new LinkedHashMap<>();
    final List<Document> documents = new ArrayList<>();
    private final Map<String, Integer> df = new HashMap<>();
    private final double averageLength;
    private static final Pattern WORD = Pattern.compile("[a-z0-9]+|[\\p{IsHan}]+");
    private static final Pattern SEED = Pattern.compile("(?<!\\d)(\\d{4,})(?!\\d)");
    private static final Pattern SEAT = Pattern.compile("P[1-4](?!\\d)", Pattern.CASE_INSENSITIVE);
    private static final Pattern STEP = Pattern.compile("第\\s*([0-9]+|[一二三四五六七八九十])\\s*步");
    private static final Pattern ROUTE = Pattern.compile("(\\d{4,})\\s*/\\s*(P[1-4])\\s*/\\s*(\\d+)",Pattern.CASE_INSENSITIVE);

    ReplayArchive(ObjectMapper mapper) throws IOException {
        JsonNode summary = read(mapper, "paired-summary.json");
        for (JsonNode file : summary.path("sources")) {
            int seed = file.path("seed").asInt();
            for (JsonNode run : read(mapper, "seed-" + seed + ".json").path("runs")) {
                JsonNode cfg = run.path("config");
                for (String field : List.of("steps", "caseResults")) {
                    for (JsonNode row : run.path(field)) {
                        boolean failed = row.path("outcome").asText().equals("ERROR");
                        if (field.equals("caseResults") && !failed) continue;
                        Ref ref = new Ref(seed, cfg.path("seat").asText(), row.path("step").asInt());
                        String prompt = row.path("prompt").asText();
                        JsonNode view = mapper.readTree(prompt.substring(prompt.lastIndexOf('\n') + 1));
                        JsonNode action = row.path("action");
                        String move = failed ? "动作被拒绝（" + row.path("errorType").asText() + "）"
                            : action.has("challenge") ? (action.get("challenge").asBoolean() ? "质疑" : "放过")
                            : "出 " + cards(action.path("play"));
                        steps.computeIfAbsent(ref, k -> new LinkedHashMap<>()).put(cfg.path("strategy").asText(),
                            new Branch(move, view, row.path("content").asText(), row.path("promptTokens").asInt() + row.path("completionTokens").asInt()));
                    }
                }
            }
        }
        for (JsonNode pair : summary.path("pairs")) {
            JsonNode difference = pair.path("firstDifference");
            boolean split = difference.has("step");
            Ref ref = new Ref(pair.path("seed").asInt(), pair.path("seat").asText(), split ? difference.get("step").asInt() : 1);
            Map<String, Branch> branches = steps.get(ref);
            String a = branches.get("state").move(), b = branches.get("history").move();
            String direction = !split ? "same" : a.equals("放过") && b.equals("质疑") ? "to_challenge"
                : a.equals("质疑") && b.equals("放过") ? "to_pass" : "play";
            index(ref, (split ? "首次分歧。" : "观察窗口内动作一致。") + describe(branches), direction);
        }
        steps.forEach((ref, branches) -> {
            if (branches.values().stream().anyMatch(b -> b.move().startsWith("动作被拒绝")))
                index(ref, "非法出牌，规则校验失败。" + describe(branches), "error");
        });
        averageLength = documents.stream().mapToInt(d -> length(d.terms())).average().orElse(1);
    }

    private static JsonNode read(ObjectMapper mapper, String file) throws IOException {
        try (var in = new ClassPathResource("replay-archive/" + file).getInputStream()) { return mapper.readTree(in); }
    }
    private static String cards(JsonNode list) {
        List<String> cards = new ArrayList<>();
        list.forEach(c -> cards.add(c.asText()));
        return String.join("、", cards);
    }
    private static String describe(Map<String, Branch> branches) {
        List<String> parts = new ArrayList<>();
        for (String strategy : List.of("state", "history")) {
            Branch b = branches.get(strategy);
            if (b == null) continue;
            String name = strategy.equals("state") ? "仅看当前局面" : "加入 " + b.view().path("public_history").size() + " 条公开事件";
            parts.add(name + "时，手牌 " + cards(b.view().path("hand")) + "，目标牌 " + b.view().path("target_card").asText() + "，选择" + b.move());
        }
        return String.join("；", parts) + "。";
    }
    private void index(Ref ref, String text, String direction) {
        var frequency = terms(text);
        documents.add(new Document(new Source(ref, text), direction, frequency));
        frequency.keySet().forEach(word -> df.merge(word, 1, Integer::sum));
    }
    private static Map<String, Integer> terms(String text) {
        Map<String, Integer> out = new HashMap<>();
        Matcher words = WORD.matcher(text.toLowerCase(Locale.ROOT));
        while (words.find()) {
            String word = words.group();
            if (!Character.isIdeographic(word.codePointAt(0)) || word.length() == 1) out.merge(word, 1, Integer::sum);
            else for (int i = 1; i < word.length(); i++) out.merge(word.substring(i - 1, i + 1), 1, Integer::sum);
        }
        return out;
    }
    private static int length(Map<String, Integer> terms) { return terms.values().stream().mapToInt(i -> i).sum(); }
    private double bm25(Document d, Set<String> words) {
        double score = 0;
        for (String w : words) {
            int tf = d.terms().getOrDefault(w, 0);
            if (tf > 0) score += Math.log1p((documents.size() - df.get(w) + .5) / (df.get(w) + .5))
                * tf * 2.2 / (tf + 1.2 * (.25 + .75 * length(d.terms()) / averageLength));
        }
        return score;
    }
    static String direction(String q) {
        if (q.matches(".*(失败|非法|拒绝|违规).*")) return "error";
        if (q.matches(".*(质疑.*(变|改|转).*(放过|不质疑)|改[为成](放过|不质疑)).*")) return "to_pass";
        if (q.matches(".*((放过|不质疑).*(变|改|转|到).*质疑|放过.*质疑|才.{0,3}质疑|改[为成]质疑|转为质疑).*")) return "to_challenge";
        if (q.matches(".*(一致|相同|无分歧).*")) return "same";
        if (q.matches(".*出牌.*(分歧|不同).*")) return "play";
        return "any";
    }
    static boolean isSearch(String q) {
        return q.matches("(?s).*(哪[些几一].{0,5}(局|对|记录|实验)|哪局|找出|找一|查找|搜索|检索|举例|其他牌局|多少对|几对).*");
    }
    private static String extract(Pattern p, String q) {
        Matcher m = p.matcher(q);
        return m.find() ? m.group() : "";
    }
    static int number(String s) {
        if (s.matches("\\d+")) {
            try { return Integer.parseInt(s); } catch (NumberFormatException e) { return -1; }
        }
        return "一二三四五六七八九十".indexOf(s) + 1;
    }
    static Ref mentioned(String q, Ref fallback) {
        var route=ROUTE.matcher(q);
        if(route.find()) return new Ref(number(route.group(1)),route.group(2).toUpperCase(Locale.ROOT),number(route.group(3)));
        String seed = extract(SEED,q), seat = extract(SEAT,q);
        Matcher step = STEP.matcher(q);
        return new Ref(seed.isEmpty() ? fallback.seed() : number(seed), seat.isEmpty() ? fallback.seat() : seat.toUpperCase(Locale.ROOT),
            step.find() ? number(step.group(1)) : fallback.step());
    }
    Result lookup(String tool, Ref ref) {
        var rows = steps.get(ref);
        if (rows == null) return new Result(tool, 0, List.of(), Map.of());
        if (tool.equals("get_public_history")) {
            Branch row = rows.get("history");
            if (row == null) return new Result(tool,0,List.of(),Map.of());
            JsonNode history = row.view().path("public_history");
            return new Result(tool, 1, List.of(new Source(ref,"历史组输入包含 " + history.size() + " 条公开事件。")), history);
        }
        return new Result(tool, 1, List.of(new Source(ref,describe(rows))), rows);
    }
    Result search(String q, String dir, Ref filter, Map<Ref, Double> semantic) {
        Set<String> words = terms(q).keySet();
        boolean filtered = !dir.equals("any") || filter.seed()!=0 || !filter.seat().isEmpty() || filter.step()!=0;
        record Match(Source source, double score) {}
        var matches = new ArrayList<Match>();
        for (Document doc : documents) {
            Ref ref = doc.source().ref();
            if (!dir.equals("any") && !doc.direction().equals(dir)) continue;
            if ((filter.seed()!=0 && filter.seed()!=ref.seed()) || (!filter.seat().isEmpty() && !filter.seat().equals(ref.seat())) || (filter.step()!=0 && filter.step()!=ref.step())) continue;
            double lexical = bm25(doc,words), vector = semantic.getOrDefault(ref,0.0);
            if (filtered || lexical > 0 || vector >= .55) matches.add(new Match(doc.source(),lexical + 3 * vector));
        }
        matches.sort(Comparator.comparingDouble(Match::score).reversed());
        return new Result("search_archive", matches.size(), matches.stream().limit(5).map(Match::source).toList(),
            Map.of("scope","每对实验的首次分歧、全程一致样例及失败步骤","retrieval",semantic.isEmpty() ? "BM25" : "BM25 + Embedding"));
    }
}
