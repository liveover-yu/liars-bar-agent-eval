package io.github.liveoveryu.eval;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.io.IOException;
import java.util.*;
import java.util.concurrent.Semaphore;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/practice")
class PracticeController {
    private static final String FACE = "A|K|Q|Joker";
    private static final String SEAT = "P[1-4]";
    record Move(@NotNull @Pattern(regexp="P[234]") String seat,
                @NotNull @Pattern(regexp="play|challenge") String phase,
                @NotNull @Pattern(regexp="A|K|Q") String target,
                @NotEmpty @Size(max=5) List<@NotNull @Pattern(regexp=FACE) String> hand,
                @Pattern(regexp=SEAT) String previousSeat, @Min(1) @Max(3) Integer count,
                @NotNull Boolean forced, @NotNull @Size(max=32) List<@NotBlank @Size(max=240) String> history) {}
    record Question(@NotBlank @Size(max=500) String question, @NotNull @Pattern(regexp=SEAT) String seat,
                    @NotNull @Pattern(regexp="A|K|Q") String target,
                    @NotEmpty @Size(max=5) List<@NotNull @Pattern(regexp=FACE) String> hand,
                    @NotNull @Pattern(regexp=SEAT) String previousSeat, @Min(1) @Max(3) @NotNull Integer count,
                    @Size(min=1,max=3) List<@NotNull @Pattern(regexp=FACE) String> revealed, Boolean choice) {}

    private static final Map<String,String> STYLE = Map.of("P2", "行事谨慎，优先使用符合目标的牌。",
        "P3", "喜欢诈唬，尤其关注隐藏虚报牌的机会。", "P4", "善于观察，留意公开出牌节奏和揭牌记录。");
    private final ReplayModels models;
    private final ObjectMapper mapper;
    private final Semaphore slots = new Semaphore(6);

    PracticeController(ReplayModels models, ObjectMapper mapper) {
        this.models = models;
        this.mapper = mapper;
    }

    @PostMapping("/move")
    Map<String,Object> move(@Valid @RequestBody Move view) {
        boolean challenge = view.phase().equals("challenge");
        if (challenge && (view.count() == null || view.previousSeat() == null || view.previousSeat().equals(view.seat())))
            throw new ApiException(400, "INVALID_OBSERVATION", "质疑需要上家的席位和出牌数");
        String rule = challenge
            ? "现在决定是否质疑上家。只返回 JSON 对象 {\"kind\":\"challenge\",\"decision\":true 或 false}。forced 为真时必须质疑。"
            : "现在暗出手中一至三张牌。只返回 JSON 对象 {\"kind\":\"play\",\"cards\":[牌面字符串]}，每张只能使用一次。";
        String system = "你是骗子酒馆牌手 " + view.seat() + "。" + STYLE.get(view.seat())
            + "目标牌及 Joker 算真牌，其他牌面均为虚报。你只知道本人手牌及公开信息。" + rule;
        String reply = complete(system, view, true);
        try {
            return validatedMove(view, mapper.readTree(reply));
        } catch (JsonProcessingException e) {
            throw invalidMove();
        }
    }

    static Map<String,Object> validatedMove(Move view, JsonNode reply) {
        if (reply == null || !view.phase().equals(reply.path("kind").asText())) throw invalidMove();
        if (view.phase().equals("challenge")) {
            JsonNode decision = reply.path("decision");
            if (!decision.isBoolean() || view.forced() && !decision.booleanValue()) throw invalidMove();
            return Map.of("kind", "challenge", "decision", decision.booleanValue());
        }
        var cards = reply.path("cards");
        if (!cards.isArray() || cards.isEmpty() || cards.size() > 3) throw invalidMove();
        var remaining = new ArrayList<>(view.hand());
        var played = new ArrayList<String>();
        for (var face : cards) {
            if (!face.isTextual() || !remaining.remove(face.textValue())) throw invalidMove();
            played.add(face.textValue());
        }
        return Map.of("kind", "play", "cards", played);
    }

    private static ApiException invalidMove() {
        return new ApiException(502, "INVALID_MODEL_MOVE", "模型返回的行动不符合本回合规则");
    }

    @PostMapping("/coach")
    Map<String,String> coach(@Valid @RequestBody Question question) {
        if ((question.revealed() == null) != (question.choice() == null) ||
            question.revealed() != null && question.revealed().size() != question.count())
            throw new ApiException(400, "INVALID_OBSERVATION", "揭牌记录需要包含练习选择和完整牌面");
        String system = """
            你是骗子酒馆陪练教练。根据所给局面，用两三句中文回答 question，仅讨论这手练习。
            target 与 Joker 为真牌。hand 是提问者自己的牌。choice 为 true 表示质疑，false 表示放过。
            revealed 为空时只能讨论决定前可见的信息，不能断言或编造上一手暗牌和结果。
            有 revealed 时，它是练习提交后的归档答案。分清当时线索与事后揭牌，不能断言一次选择的胜率。
            """;
        return Map.of("answer", complete(system, question, false));
    }

    private String complete(String system, Object observation, boolean json) {
        if (!models.chat.enabled()) throw new ApiException(503, "NOT_CONFIGURED", "服务端尚未配置陪练模型");
        if (!slots.tryAcquire()) throw new ApiException(429, "BUSY", "模型席位繁忙，请稍后重试");
        try (var request = new ReplayModels.Request()) {
            return models.complete(List.of(Map.of("role", "system", "content", system),
                Map.of("role", "user", "content", mapper.writeValueAsString(observation))), json, request);
        } catch (IOException e) {
            throw new ApiException(502, "MODEL_UNAVAILABLE", "模型本次未能回答");
        } finally {
            slots.release();
        }
    }
}
