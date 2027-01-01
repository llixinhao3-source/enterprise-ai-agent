package demo;

import java.io.IOException;
import java.net.URI;
import java.net.http.*;
import java.time.Duration;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.transaction.annotation.Transactional;
import java.util.*;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.core.io.ClassPathResource;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import tools.jackson.databind.ObjectMapper;

@SpringBootApplication
@RestController
@RequestMapping("/reports")
public class Reports {
    private final JdbcTemplate db;
    private final HttpServletRequest request;
    private final HttpClient client = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).connectTimeout(Duration.ofSeconds(3)).build();
    record Actor(String department, String member, String role, Map<String,List<String>> roster) {
        boolean demo() { return role.equals("demo"); }
        boolean ownOnly() { return role.equals("submitter"); }
        void require(String needed) {
            if (!demo() && !role.equals(needed)) throw new ResponseStatusException(HttpStatus.FORBIDDEN);
        }
    }

    private Actor actor() { return (Actor)request.getAttribute("identity"); }

    @ModelAttribute
    void authenticate(@RequestHeader(value="Authorization",defaultValue="") String auth)
            throws IOException, InterruptedException {
        if ("demo".equals(System.getenv("REPORT_MODE"))) {
            request.setAttribute("identity",new Actor("@demo","@demo","demo",Map.of()));
            return;
        }
        if (!auth.startsWith("Bearer ")) throw new ResponseStatusException(HttpStatus.UNAUTHORIZED);
        var query=HttpRequest.newBuilder(URI.create(System.getenv("LIBRARY_URL")+"/report-identity"))
            .timeout(Duration.ofSeconds(5)).header("Authorization",auth).build();
        var reply=client.send(query,HttpResponse.BodyHandlers.ofString());
        if (reply.statusCode()!=200) throw new ResponseStatusException(
            reply.statusCode()==401 ? HttpStatus.UNAUTHORIZED : HttpStatus.SERVICE_UNAVAILABLE);
        var user=mapper.readValue(reply.body(),Actor.class);
        if (user.demo() || user.member().isBlank() || user.department().isBlank())
            throw new ResponseStatusException(HttpStatus.FORBIDDEN);
        request.setAttribute("identity",user);
    }

    @GetMapping("/me")
    Actor me() { return actor(); }

    @GetMapping("/studio")
    org.springframework.http.ResponseEntity<String> studio() throws IOException, InterruptedException {
        return relay("/studio",null);
    }

    @GetMapping("/studio/usage")
    org.springframework.http.ResponseEntity<String> studioUsage() throws IOException, InterruptedException {
        actor().require("submitter");
        return relay("/studio/usage",null);
    }

    @PutMapping("/studio/{action}")
    org.springframework.http.ResponseEntity<String> studioAction(@PathVariable String action, @RequestBody String body)
            throws IOException, InterruptedException {
        actor().require(switch (action) {
            case "preview", "publish", "restore", "register", "deliver", "schedule" -> "admin";
            case "submit", "suggest", "bundle", "withdraw", "lookup" -> "submitter";
            case "vote" -> "reviewer";
            default -> throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        });
        return relay("/studio/"+action,body);
    }

    private org.springframework.http.ResponseEntity<String> forward(String path, String body)
            throws IOException, InterruptedException {
        actor().require("admin");
        return relay(path,body);
    }

    private org.springframework.http.ResponseEntity<String> relay(String path, String body)
            throws IOException, InterruptedException {
        if (path.startsWith("/studio") && actor().demo())
            throw new ResponseStatusException(HttpStatus.FORBIDDEN);
        var query = HttpRequest.newBuilder(URI.create(System.getenv("LIBRARY_URL")+path))
            .timeout(Duration.ofSeconds(path.endsWith("/evaluate") || path.equals("/studio/deliver") || path.equals("/studio/bundle") || path.equals("/studio/submit") || path.equals("/studio/suggest") ? 600 : 10));
        if (!actor().demo()) query.header("Authorization",request.getHeader("Authorization"));
        if (body != null) query.header("Content-Type","application/json").PUT(HttpRequest.BodyPublishers.ofString(body));
        var reply = client.send(query.build(),HttpResponse.BodyHandlers.ofString());
        return org.springframework.http.ResponseEntity.status(reply.statusCode())
            .header("Cache-Control","no-store").header("Content-Type","application/json").body(reply.body());
    }

    @GetMapping("/improvement/{scene}")
    org.springframework.http.ResponseEntity<String> improvement(@PathVariable String scene)
            throws IOException, InterruptedException {
        if (!scenes.containsKey(scene)) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        return forward("/improvement/"+scene,null);
    }

    @PutMapping("/improvement/{scene}/{action}")
    org.springframework.http.ResponseEntity<String> experiment(@PathVariable String scene,
            @PathVariable String action, @RequestBody String body) throws IOException, InterruptedException {
        if (!scenes.containsKey(scene) || !Set.of("case","evaluate","release","rollout","verdict","diagnose").contains(action))
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        return forward("/improvement/"+scene+"/"+action,body);
    }

    @GetMapping("/solution-delivery")
    org.springframework.http.ResponseEntity<String> deliveryCatalog() throws IOException, InterruptedException {
        return forward("/solution-delivery", null);
    }

    @PutMapping("/solution-delivery")
    org.springframework.http.ResponseEntity<String> deliveryCheck(@RequestBody String body)
            throws IOException, InterruptedException {
        return forward("/solution-delivery", body);
    }

    @GetMapping("/operations/impact")
    org.springframework.http.ResponseEntity<String> impact(@RequestParam(required=false) String period)
            throws IOException, InterruptedException {
        if (period != null && !period.matches("20[0-9]{2}-(0[1-9]|1[0-2])"))
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        return forward(period == null ? "/operations/impact" : "/operations/impact?period="+period,null);
    }

    @GetMapping("/operations")
    org.springframework.http.ResponseEntity<String> operations(@RequestParam(required=false) String period)
            throws IOException, InterruptedException {
        if (period != null && !period.matches("20[0-9]{2}-(0[1-9]|1[0-2])"))
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        return forward(period == null ? "/operations" : "/operations?period="+period,null);
    }

    @GetMapping("/tool-center")
    org.springframework.http.ResponseEntity<String> tools() throws IOException, InterruptedException {
        return forward("/tool-center",null);
    }

    @PutMapping("/tool-center/{name}")
    org.springframework.http.ResponseEntity<String> toolPolicy(@PathVariable String name,@RequestBody String body)
            throws IOException, InterruptedException {
        if (!name.matches("[a-zA-Z_][a-zA-Z0-9_]*"))
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        return forward("/tool-center/"+name,body);
    }

    @GetMapping("/resources")
    org.springframework.http.ResponseEntity<String> resources() throws IOException, InterruptedException {
        return forward("/resources",null);
    }

    @PutMapping("/resources/{subject}")
    org.springframework.http.ResponseEntity<String> configure(@PathVariable String subject,@RequestBody String body)
            throws IOException, InterruptedException {
        if (!subject.matches("[a-z0-9_-]{1,48}|[*]|@demo"))
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        return forward("/resources/"+subject,body);
    }

    @PutMapping("/budget")
    org.springframework.http.ResponseEntity<String> budget(@RequestBody String body)
            throws IOException, InterruptedException {
        return forward("/budget",body);
    }

    @GetMapping("/audit")
    List<Map<String,Object>> audit() {
        actor().require("admin");
        return db.queryForList("""
            SELECT actor,position_name,job,action,recorded FROM report_audit
            WHERE department=? ORDER BY seq DESC LIMIT 100
            """,actor().department());
    }

    private void log(UUID id,String action) {
        db.update("INSERT INTO report_audit(department,actor,position_name,job,action) VALUES(?,?,?,?,?)",
                  actor().department(),actor().member(),actor().role(),id,action);
    }
    private final ObjectMapper mapper;
    private final Map<String, String> scenes = new LinkedHashMap<>();

    private final Map<String, String> monthlyScenes = new LinkedHashMap<>();

    public Reports(JdbcTemplate db, ObjectMapper mapper, HttpServletRequest request) throws IOException {
        this.request=request;
        this.db = db;
        this.mapper = mapper;
        try (var stream = new ClassPathResource("scenarios.json").getInputStream()) {
            mapper.readTree(stream).properties().forEach(entry ->
                scenes.put(entry.getKey(), entry.getValue().get("title").asString()));
        }
        try (var stream = new ClassPathResource("documents.json").getInputStream()) {
            var rules = mapper.readTree(stream);
            scenes.forEach((key, title) -> {
                if (rules.has(key)) monthlyScenes.put(key, title);
            });
        }
    }

    public static void main(String[] args) {
        SpringApplication.run(Reports.class, args);
    }

    record Submission(UUID id, String scene, String period, String source) {}
    record Review(String decision, String note) {}

    @GetMapping("/monthly-scenes")
    Map<String, String> monthlyScenes() { return monthlyScenes; }

    @GetMapping("/scenes")
    Map<String, String> scenes() { return scenes; }

    @GetMapping
    List<Map<String, Object>> recent() {
        return db.queryForList("""
            SELECT id, scene, period, source, state, created, attempts,creator,reviewer
            FROM report_jobs WHERE department=? AND (NOT ? OR creator=?) ORDER BY created DESC LIMIT 30
            """,actor().department(),actor().ownOnly(),actor().member());
    }

    @GetMapping("/{id}")
    Map<String, Object> detail(@PathVariable UUID id) {
        var rows = db.queryForList("""
            SELECT id,scene,period,source,state,attempts,creator,reviewer,note,error,result::text AS result
            FROM report_jobs WHERE id=? AND department=? AND (NOT ? OR creator=?)
            """, id,actor().department(),actor().ownOnly(),actor().member());
        if (rows.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        var row = rows.getFirst();
        if (row.get("result") instanceof String json) row.put("result", mapper.readTree(json));
        return row;
    }

    @Transactional
    @PostMapping
    @ResponseStatus(HttpStatus.ACCEPTED)
    Map<String, Object> submit(@RequestBody Submission body) {
        actor().require("submitter");
        if (body.id == null || !monthlyScenes.containsKey(body.scene)
                || !("sample".equals(body.source) || "library".equals(body.source))
                || body.period == null || !body.period.matches("20[0-9]{2}-(0[1-9]|1[0-2])"))
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        int added=db.update("""
            INSERT INTO report_jobs(id,scene,period,source,state,department,creator) VALUES(?,?,?,?,'queued',?,?)
            ON CONFLICT (id) DO NOTHING
            """, body.id, body.scene, body.period, body.source,actor().department(),actor().member());
        if (added==1) log(body.id,"submitted");
        var row = detail(body.id);
        if (!body.scene.equals(row.get("scene")) || !body.period.equals(row.get("period"))
                || !body.source.equals(row.get("source")))
            throw new ResponseStatusException(HttpStatus.CONFLICT);
        return row;
    }

    @Transactional
    @PostMapping("/{id}/review")
    Map<String, Object> review(@PathVariable UUID id, @RequestBody Review body) {
        actor().require("reviewer");
        if (!actor().demo() && actor().member().equals(detail(id).get("creator")))
            throw new ResponseStatusException(HttpStatus.FORBIDDEN);
        String note = body.note == null ? "" : body.note.strip();
        if (!("approved".equals(body.decision) || "returned".equals(body.decision))
                || note.length() > 300 || ("returned".equals(body.decision) && note.isBlank()))
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        int count = db.update("""
            UPDATE report_jobs SET state=?,note=?,reviewer=?,updated=now() WHERE id=? AND department=? AND state='ready'
            """, body.decision, note,actor().member(),id,actor().department());
        if (count != 1) throw new ResponseStatusException(HttpStatus.CONFLICT);
        log(id,body.decision);
        return detail(id);
    }
}
