package io.github.liveoveryu.eval;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.function.Consumer;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/** OpenAI-compatible chat and optional embeddings, with separate server-side credentials. */
@Component
class ReplayModels {
    record Endpoint(String base, String key, String model) {
        boolean enabled() { return !base.isBlank() && !key.isBlank() && !model.isBlank(); }
        @Override public String toString() { return model; }
    }
    static class Request implements AutoCloseable {
        private HttpURLConnection connection;
        private boolean closed;
        synchronized void use(HttpURLConnection c) throws IOException {
            if (closed) throw new InterruptedIOException("cancelled");
            connection = c;
        }
        synchronized boolean closed() { return closed; }
        @Override public synchronized void close() {
            closed = true;
            if (connection != null) connection.disconnect();
        }
    }
    final Endpoint chat, embeddings;
    private final ObjectMapper mapper;
    private List<double[]> indexed;

    ReplayModels(ObjectMapper mapper,
        @Value("${REPLAY_API_BASE:https://api.deepseek.com}") String base, @Value("${REPLAY_API_KEY:}") String key,
        @Value("${REPLAY_MODEL:}") String model, @Value("${REPLAY_EMBED_BASE:}") String embedBase,
        @Value("${REPLAY_EMBED_KEY:}") String embedKey, @Value("${REPLAY_EMBED_MODEL:}") String embedModel) {
        this.mapper = mapper;
        chat = new Endpoint(base,key,model);
        embeddings = new Endpoint(embedBase,embedKey,embedModel);
    }
    private InputStream post(Endpoint endpoint, String path, Map<String,Object> body, Request request) throws IOException {
        var c = (HttpURLConnection) URI.create(endpoint.base().replaceAll("/+$","") + path).toURL().openConnection();
        request.use(c);
        try {
            c.setInstanceFollowRedirects(false);
            c.setConnectTimeout(8000);
            c.setReadTimeout(22000);
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type","application/json");
            c.setRequestProperty("Authorization","Bearer " + endpoint.key());
            try (var out = c.getOutputStream()) { mapper.writeValue(out,body); }
            int status = c.getResponseCode();
            if (status / 100 != 2) throw new IOException("provider HTTP " + status);
            return c.getInputStream();
        } catch (IOException | RuntimeException e) { c.disconnect(); throw e; }
    }
    JsonNode plan(List<Object> messages, List<Object> tools, Request request) throws IOException {
        var body = Map.<String,Object>of("model",chat.model(),"messages",messages,"tools",tools,
            "tool_choice","auto","max_tokens",512,"stream",false);
        try (var in = post(chat, "/chat/completions", body, request)) {
            return mapper.readTree(in).path("choices").path(0).path("message");
        }
    }
    String complete(List<Object> messages, boolean json, Request request) throws IOException {
        var body = new HashMap<String,Object>();
        body.put("model", chat.model());
        body.put("messages", messages);
        body.put("max_tokens", json ? 160 : 400);
        body.put("stream", false);
        if (json) body.put("response_format", Map.of("type", "json_object"));
        try (var in = post(chat, "/chat/completions", body, request)) {
            var choice = mapper.readTree(in).path("choices").path(0);
            var content = choice.path("message").path("content");
            if (!content.isTextual() || content.asText().isBlank() || "length".equals(choice.path("finish_reason").asText()))
                throw new IOException("incomplete response");
            return content.asText().strip();
        }
    }
    void answer(List<Object> messages, Request request, Consumer<String> token) throws IOException {
        var body = Map.<String,Object>of("model",chat.model(),"messages",messages,"stream",true,"max_tokens",600);
        try (var in = post(chat, "/chat/completions", body, request)) {
            var reader = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8));
            boolean received = false, finished = false;
            for (String line; (line=reader.readLine())!=null;) {
                if (!line.startsWith("data:")) continue;
                String data = line.substring(5).strip();
                if (data.equals("[DONE]")) { finished = true; break; }
                if (data.isEmpty()) continue;
                var choice = mapper.readTree(data).path("choices").path(0);
                String content = choice.path("delta").path("content").asText("");
                if (!content.isEmpty()) { token.accept(content); received = true; }
                if ("stop".equals(choice.path("finish_reason").asText())) finished = true;
            }
            if (!received || !finished) throw new IOException("incomplete stream");
        }
    }
    private List<double[]> vectors(List<String> texts, Request request) throws IOException {
        try (var in = post(embeddings, "/embeddings", Map.of("model",embeddings.model(),"input",texts), request)) {
            var result=new double[texts.size()][];
            for (var item : mapper.readTree(in).path("data")) {
                int i=item.path("index").asInt(-1);
                if (i<0 || i>=result.length || result[i]!=null) throw new IOException("embedding index");
                double[] vector=mapper.treeToValue(item.path("embedding"),double[].class);
                double norm=Math.sqrt(Arrays.stream(vector).map(v->v*v).sum());
                if (!Double.isFinite(norm) || norm==0) throw new IOException("invalid embedding");
                for(int j=0;j<vector.length;j++) vector[j]/=norm;
                result[i]=vector;
            }
            for(var row:result) if(row==null) throw new IOException("missing embedding");
            return Arrays.asList(result);
        }
    }
    private synchronized List<double[]> archiveVectors(ReplayArchive archive, Request request) throws IOException {
        if (indexed == null) {
            var texts = archive.documents.stream().map(d -> d.source().text()).toList();
            indexed = vectors(texts, request);
        }
        return indexed;
    }
    Map<ReplayArchive.Ref,Double> similar(ReplayArchive archive,String question,Request request) throws IOException {
        if (!embeddings.enabled()) return Map.of();
        var rows = archiveVectors(archive, request);
        double[] query=vectors(List.of(question),request).getFirst();
        var scores=new HashMap<ReplayArchive.Ref,Double>();
        for(int i=0;i<rows.size();i++) {
            var row=rows.get(i);
            if(row.length!=query.length) throw new IOException("embedding dimensions");
            double score=0;
            for(int j=0;j<query.length;j++) score+=row[j]*query[j];
            scores.merge(archive.documents.get(i).source().ref(),score,Math::max);
        }
        return scores;
    }
}
