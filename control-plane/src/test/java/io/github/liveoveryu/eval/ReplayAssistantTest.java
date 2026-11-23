package io.github.liveoveryu.eval;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;

class ReplayAssistantTest {
    private final ObjectMapper json=new ObjectMapper();
    private final ReplayArchive.Ref featured=new ReplayArchive.Ref(1201,"P3",3);

    @Test void archiveSeparatesCurrentHistoryFromGlobalSearch() throws Exception {
        var archive=new ReplayArchive(json);
        assertFalse(ReplayArchive.isSearch("这一步看到了哪些公开事件？"));
        assertEquals(featured,ReplayArchive.mentioned("1201/P3/3",new ReplayArchive.Ref(1208,"P1",1)));
        var step=archive.lookup("get_step",featured);
        assertTrue(step.sources().getFirst().text().contains("选择放过"));
        assertEquals(16,((com.fasterxml.jackson.databind.JsonNode) archive.lookup("get_public_history",featured).data()).size());
        var all=new ReplayArchive.Ref(0,"",0);
        assertEquals(7,archive.search("放过改为质疑","to_challenge",all,Map.of()).matches());
        assertEquals(2,archive.search("动作被拒绝","error",all,Map.of()).matches());
        assertEquals(0,archive.search("找出9999的局","any",new ReplayArchive.Ref(9999,"",0),Map.of()).matches());
    }

    @Test void providerReceivesToolResultsAndStreamsRealDeltas() throws Exception {
        var provider=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        var calls=new AtomicInteger();
        var rounds=new ArrayList<com.fasterxml.jackson.databind.JsonNode>();
        provider.createContext("/chat/completions",exchange->{
            var body=json.readTree(exchange.getRequestBody()); rounds.add(body);
            String response;
            if(calls.getAndIncrement()==0) {
                var tool=Map.of("id","lookup","type","function","function",Map.of("name","get_step","arguments",json.writeValueAsString(featured)));
                response=json.writeValueAsString(Map.of("choices",List.of(Map.of("message",Map.of("role","assistant","tool_calls",List.of(tool))))));
            } else {
                response="data: {\"choices\":[{\"delta\":{\"content\":\"放过\"}}]}\n\ndata: {\"choices\":[{\"delta\":{\"content\":\"和质疑\"}}]}\n\ndata: [DONE]\n\n";
            }
            byte[] bytes=response.getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(200,bytes.length);
            try(var out=exchange.getResponseBody()){out.write(bytes);}
        });
        var embedCalls=new AtomicInteger();
        provider.createContext("/embeddings",exchange->{
            embedCalls.incrementAndGet();
            var in=json.readTree(exchange.getRequestBody()).get("input");
            var vectors=new ArrayList<Object>();
            for(int i=0;i<in.size();i++) vectors.add(Map.of("index",i,"embedding",List.of(1.0,2.0)));
            var bytes=json.writeValueAsBytes(Map.of("data",vectors));
            exchange.sendResponseHeaders(200,bytes.length);
            try(var out=exchange.getResponseBody()){out.write(bytes);}
        });
        provider.start();
        String url="http://127.0.0.1:"+provider.getAddress().getPort();
        var models=new ReplayModels(json,url,"test","model",url,"test","embedding");
        var archive=new ReplayArchive(json);
        var app=new ReplayAssistantController(archive,models,json);
        try {
            var req=new ReplayModels.Request();
            var scores=models.similar(archive,"哪些局从放过变成质疑",req);
            assertFalse(scores.isEmpty()); models.similar(archive,"另一个问题",req);
            assertEquals(3,embedCalls.get(),"index once, embed each question");
            MockMvc mvc=MockMvcBuilders.standaloneSetup(app).build();
            var ask=new ReplayAssistantController.Ask(UUID.randomUUID(),"这一步怎么选",1201,"P3",3,false);
            var pending=mvc.perform(post("/api/replay-assistant/ask").contentType("application/json")
                .content(json.writeValueAsBytes(ask))).andReturn();
            pending.getAsyncResult(5000);
            String stream=mvc.perform(asyncDispatch(pending)).andReturn().getResponse().getContentAsString(StandardCharsets.UTF_8);
            assertEquals(2,calls.get());
            assertEquals(3,rounds.getFirst().path("tools").size());
            var toolResult=rounds.getLast().path("messages").get(rounds.getLast().path("messages").size()-1);
            assertEquals("lookup",toolResult.path("tool_call_id").asText());
            assertTrue(toolResult.path("content").asText().contains("选择放过"));
            assertTrue(rounds.getLast().path("stream").asBoolean());
            assertTrue(stream.contains("\"evidence\"") && stream.contains("放过") && stream.contains("和质疑") && stream.contains("\"done\""));
            // A provider refusing the next planning request must leave local evidence in the stream.
            provider.removeContext("/chat/completions");
            var failed=mvc.perform(post("/api/replay-assistant/ask").contentType("application/json").content(json.writeValueAsBytes(ask))).andReturn();
            failed.getAsyncResult(5000);
            var fallback=mvc.perform(asyncDispatch(failed)).andReturn().getResponse().getContentAsString(StandardCharsets.UTF_8);
            assertTrue(fallback.contains("\"evidence\"") && fallback.contains("\"failure\""));
        } finally { app.stop(); provider.stop(0); }
    }
}
