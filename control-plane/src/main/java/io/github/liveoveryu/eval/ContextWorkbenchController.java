package io.github.liveoveryu.eval;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.UUID;

import jakarta.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

/** Keeps the Java-hosted Vue UI on the same origin as the local context workbench. */
@RestController
@RequestMapping("/context-api")
class ContextWorkbenchController {
    private final URI runner;
    private final HttpClient http = HttpClient.newBuilder()
        .connectTimeout(Duration.ofSeconds(3)).build();

    ContextWorkbenchController(@Value("${CONTEXT_WORKBENCH_URL:http://127.0.0.1:8091}") String endpoint) {
        runner = URI.create(endpoint);
    }

    @GetMapping("/options")
    ResponseEntity<byte[]> options(HttpServletRequest client) {
        return forward("/options", null, client);
    }

    @PostMapping(value="/runs", consumes=MediaType.APPLICATION_JSON_VALUE)
    ResponseEntity<byte[]> create(@RequestBody byte[] body, HttpServletRequest client) {
        if (body.length > 2 * 1024 * 1024) return ResponseEntity.status(413).build();
        return forward("/runs", body, client);
    }

    @GetMapping("/runs/{id}")
    ResponseEntity<byte[]> progress(@PathVariable UUID id, HttpServletRequest client) {
        return forward("/runs/" + id, null, client);
    }

    @GetMapping("/runs/{id}/results")
    ResponseEntity<byte[]> results(@PathVariable UUID id, HttpServletRequest client) {
        return forward("/runs/" + id + "/results", null, client);
    }

    private ResponseEntity<byte[]> forward(String path, byte[] body, HttpServletRequest client) {
        var request = HttpRequest.newBuilder(runner.resolve("/context-api" + path))
            .timeout(Duration.ofSeconds(30));
        for (String name : new String[]{"Origin", "Sec-Fetch-Site"}) {
            if (client.getHeader(name) != null) request.header(name, client.getHeader(name));
        }
        if (body == null) request.GET();
        else request.header("Content-Type", "application/json").POST(HttpRequest.BodyPublishers.ofByteArray(body));
        try {
            var result = http.send(request.build(), HttpResponse.BodyHandlers.ofByteArray());
            return ResponseEntity.status(result.statusCode()).contentType(MediaType.APPLICATION_JSON).body(result.body());
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        } catch (IOException ignored) {
            // The standalone runner and the historical card control plane can start independently.
        }
        throw new ApiException(503, "WORKBENCH_OFFLINE", "请先启动上下文评测工作台");
    }
}
