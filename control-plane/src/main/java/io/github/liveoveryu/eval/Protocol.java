package io.github.liveoveryu.eval;

import jakarta.validation.constraints.*;
import com.fasterxml.jackson.annotation.JsonInclude;
import java.time.Instant;
import java.util.List;
import java.util.Map;

public final class Protocol {
    private Protocol() {}
    public static final String SUITE = "probe-v2";
    public static final String SHORT_GAME = "shortgame-v1";
    public static final List<String> BOARDS = List.of("noQ_1", "noQ_2", "noQ_3", "noQ_A2", "noQ_A3", "AJJ_2", "QQQ_2", "QQJ_3");
    public record CreateRequest(String mode, String model, List<String> boards, String ruleBase,
        Integer repeats, Long seed, Double temperature, Integer maxAttempts, Integer maxCalls,
        Integer timeoutSeconds, Integer maxOutputTokens, String suiteVersion, String strategy,
        String seat, Integer stepLimit) {
        public CreateRequest(String mode, String model, List<String> boards, String ruleBase,
                Integer repeats, Long seed, Double temperature, Integer maxAttempts, Integer maxCalls,
                Integer timeoutSeconds, Integer maxOutputTokens) {
            this(mode, model, boards, ruleBase, repeats, seed, temperature, maxAttempts, maxCalls,
                    timeoutSeconds, maxOutputTokens, null, null, null, null);
        }
    }
    // Omit new, unused fields so the canonical JSON hash of existing probe requests is unchanged.
    @JsonInclude(JsonInclude.Include.NON_NULL)
    public record Config(String mode, String model, List<String> boards, String ruleBase,
        int repeats, long seed, double temperature, int maxAttempts, int maxCalls,
        int timeoutSeconds, int maxOutputTokens, String suiteVersion, String strategy, String seat,
        Integer stepLimit) {
        boolean shortGame() { return SHORT_GAME.equals(suiteVersion); }
    }
    public record RunView(String runId, String status, Config config, String suiteVersion,
        int totalCases, int completedCases, int successCases, int failureCases, int callCount,
        Instant createdAt, Instant updatedAt, String lastError) {}
    public record CreateResult(RunView run, boolean created) {}
    public record ClaimRequest(@NotBlank @Size(max=128) String workerId) {}
    public record LeaseRequest(@NotBlank String leaseToken) {}
    public record CaseView(String caseId, String probeId, int repeatIndex, long seed) {}
    public record Claim(String runId, String leaseToken, int leaseSeconds, Instant leaseExpiresAt,
        Config config, String suiteVersion, List<CaseView> cases, List<String> completedCaseIds) {}
    public record LeaseView(Instant leaseExpiresAt, int leaseSeconds) {}
    public record AttemptRequest(@NotBlank String leaseToken, @NotBlank String caseId, @NotBlank String attemptId,
        @Min(1) @Max(32) Integer step) {
        public AttemptRequest(String leaseToken, String caseId, String attemptId) {
            this(leaseToken, caseId, attemptId, null);
        }
    }
    public record AttemptView(String attemptId, int attemptNumber, int totalCalls) {}
    public record AttemptResult(AttemptView attempt, boolean created) {}
    public record StepRequest(@NotBlank String leaseToken, @NotNull @Min(1) @Max(32) Integer step,
        Map<String,Object> action, @Pattern(regexp="[a-fA-F0-9]{64}") String stateHash, Boolean terminal,
        @Size(max=128) String reason, @Size(max=2048) List<Map<String,Object>> events,
        @NotNull @Size(max=100000) String prompt, @NotNull @Size(max=200000) String content,
        @NotBlank @Size(max=200) String modelVersion, @NotNull @PositiveOrZero Long promptTokens,
        @NotNull @PositiveOrZero Long completionTokens, @NotNull @PositiveOrZero Long latencyMs,
        @NotBlank String outcome, @Size(max=32) String errorType, @Size(max=4000) String errorMessage,
        @NotNull Boolean retryable, @Size(max=200) String requestId) {}
    public record FinishRequest(@NotBlank String leaseToken, @NotBlank String outcome,
        @NotNull Boolean retryable, Boolean wasChallenged, Boolean referenceDecision,
        String errorType, @Size(max=4000) String errorMessage,
        @NotNull @PositiveOrZero Long latencyMs, @NotNull @PositiveOrZero Long promptTokens,
        @NotNull @PositiveOrZero Long completionTokens,
        @NotBlank @Pattern(regexp="[a-fA-F0-9]{64}") String promptHash,
        @NotBlank @Size(max=200) String modelVersion, @NotBlank String suiteVersion,
        @NotNull @Size(max=200000) String content, @Size(max=100000) String prompt,
        @Size(max=200) String requestId, @Pattern(regexp="[a-fA-F0-9]{64}") String workerCodeHash) {
        public FinishRequest(String leaseToken, String outcome, Boolean retryable, Boolean wasChallenged,
            Boolean referenceDecision, String errorType, String errorMessage, Long latencyMs,
            Long promptTokens, Long completionTokens, String promptHash, String modelVersion,
            String suiteVersion, String content) {
            this(leaseToken,outcome,retryable,wasChallenged,referenceDecision,errorType,errorMessage,
                latencyMs,promptTokens,completionTokens,promptHash,modelVersion,suiteVersion,content,null,null,null);
        }
    }
    public record FailRequest(@NotBlank String leaseToken, @NotBlank @Size(max=80) String code,
        @NotBlank @Size(max=4000) String message) {}
    public record Page(List<Map<String,Object>> items, int total, int page, int size) {}
}
