package io.github.liveoveryu.eval;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.util.*;
import java.util.concurrent.ConcurrentLinkedQueue;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.converter.json.MappingJackson2HttpMessageConverter;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

class PracticeControllerTest {
    private final ObjectMapper json = new ObjectMapper();
    private final Queue<String> replies = new ConcurrentLinkedQueue<>();
    private final Queue<JsonNode> requests = new ConcurrentLinkedQueue<>();
    private HttpServer provider;
    private MockMvc mvc;

    @BeforeEach void startProvider() throws Exception {
        provider = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        provider.createContext("/chat/completions", exchange -> {
            try (exchange) {
                requests.add(json.readTree(exchange.getRequestBody()));
                if (!"Bearer fixture-provider-key".equals(exchange.getRequestHeaders().getFirst("Authorization"))) {
                    exchange.sendResponseHeaders(401, -1);
                    return;
                }
                String reply = replies.poll();
                if (reply == null) {
                    exchange.sendResponseHeaders(503, -1);
                    return;
                }
                var response = Map.of("choices", List.of(Map.of("message", Map.of("content", reply))));
                byte[] bytes = json.writeValueAsBytes(response);
                exchange.sendResponseHeaders(200, bytes.length);
                exchange.getResponseBody().write(bytes);
            }
        });
        provider.start();
        mvc = mvcFor("fixture-model");
    }

    @AfterEach void stopProvider() {
        provider.stop(0);
    }

    private MockMvc mvcFor(String model) {
        String base = "http://127.0.0.1:" + provider.getAddress().getPort();
        var models = new ReplayModels(json, base, "fixture-provider-key", model, "", "", "");
        return MockMvcBuilders.standaloneSetup(new PracticeController(models, json))
            .setControllerAdvice(new ApiExceptionHandler())
            .setMessageConverters(new MappingJackson2HttpMessageConverter(json))
            .addFilters(new ApiKeyFilter("fixture-control-key", json)).build();
    }

    private ResultActions call(String path, Object view) throws Exception {
        return mvc.perform(post("/api/practice/" + path).header("X-API-Key", "fixture-control-key")
            .contentType("application/json").content(json.writeValueAsBytes(view)));
    }

    private JsonNode observation(JsonNode providerRequest) throws Exception {
        JsonNode messages = providerRequest.path("messages");
        assertEquals(2, messages.size());
        assertEquals("system", messages.get(0).path("role").asText());
        assertEquals("user", messages.get(1).path("role").asText());
        return json.readTree(messages.get(1).path("content").asText());
    }

    private PracticeController.Move play(String seat, List<String> hand) {
        return new PracticeController.Move(seat, "play", "Q", hand, null, null, false, List.of("第 1 轮开始"));
    }

    @Test void threeSeatsSendIndependentHandsAndPublicHistory() throws Exception {
        var views = List.of(play("P2", List.of("K", "K")), play("P3", List.of("Q", "Joker")), play("P4", List.of("A")));
        for (var view : views) {
            replies.add(json.writeValueAsString(Map.of("kind", "play", "cards", view.hand())));
            call("move", view).andExpect(status().isOk()).andExpect(jsonPath("$.cards.length()").value(view.hand().size()));
        }
        assertEquals(3, requests.size());
        for (var view : views) {
            var request = requests.remove();
            assertEquals("json_object", request.at("/response_format/type").asText());
            assertTrue(request.at("/messages/0/content").asText().contains(view.seat()));
            assertEquals(json.valueToTree(view), observation(request));
        }
    }

    @Test void rejectsExcessDuplicateCardsAndForcedPassButAcceptsForcedChallenge() throws Exception {
        replies.add("{\"kind\":\"play\",\"cards\":[\"Q\",\"Q\"]}");
        call("move", play("P2", List.of("Q", "A"))).andExpect(status().isBadGateway())
            .andExpect(jsonPath("$.code").value("INVALID_MODEL_MOVE"));
        var challenge = new PracticeController.Move("P3", "challenge", "A", List.of("K"), "P2", 2, true, List.of());
        replies.add("{\"kind\":\"challenge\",\"decision\":false}");
        call("move", challenge).andExpect(status().isBadGateway()).andExpect(jsonPath("$.code").value("INVALID_MODEL_MOVE"));
        replies.add("{\"kind\":\"challenge\",\"decision\":true}");
        call("move", challenge).andExpect(status().isOk()).andExpect(jsonPath("$.decision").value(true));
    }

    @Test void coachSeesOnlyThePlayersViewUntilAChoiceIsSubmitted() throws Exception {
        var before = new PracticeController.Question("上家可信么", "P1", "Q", List.of("A"), "P4", 2, null, null);
        replies.add("上家暗出两张牌。");
        call("coach", before).andExpect(status().isOk()).andExpect(jsonPath("$.answer").value("上家暗出两张牌。"));
        var first = observation(requests.remove());
        assertEquals(json.valueToTree(before), first);
        assertTrue(first.path("revealed").isNull());
        assertTrue(first.path("choice").isNull());

        var after = new PracticeController.Question("现在揭了什么", "P1", "Q", List.of("A"), "P4", 2, List.of("Q", "K"), false);
        replies.add("归档揭牌中有一张 K。");
        call("coach", after).andExpect(status().isOk());
        var graded = observation(requests.remove());
        assertEquals(json.valueToTree(after), graded);
        assertEquals("K", graded.at("/revealed/1").asText());
        assertFalse(graded.get("choice").booleanValue());

        var premature = new PracticeController.Question("上家可信么", "P1", "Q", List.of("A"), "P4", 2, List.of("Q", "K"), null);
        call("coach", premature).andExpect(status().isBadRequest()).andExpect(jsonPath("$.code").value("INVALID_OBSERVATION"));
        assertTrue(requests.isEmpty());
    }

    @Test void unauthorizedUnconfiguredAndUnavailableCallsReportTheirOwnErrors() throws Exception {
        var view = play("P4", List.of("A"));
        for (String path : List.of("move", "coach")) {
            mvc.perform(post("/api/practice/" + path).contentType("application/json").content("{}"))
                .andExpect(status().isUnauthorized()).andExpect(jsonPath("$.code").value("UNAUTHORIZED"));
        }
        mvc = mvcFor("");
        call("move", view).andExpect(status().isServiceUnavailable()).andExpect(jsonPath("$.code").value("NOT_CONFIGURED"));
        assertTrue(requests.isEmpty());
        mvc = mvcFor("fixture-model");
        call("move", view).andExpect(status().isBadGateway()).andExpect(jsonPath("$.code").value("MODEL_UNAVAILABLE"));
        assertEquals(1, requests.size());
    }
}
