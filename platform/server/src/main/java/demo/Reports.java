package demo;

import java.io.IOException;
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
    private final ObjectMapper mapper;
    private final Map<String, String> scenes = new LinkedHashMap<>();

    public Reports(JdbcTemplate db, ObjectMapper mapper) throws IOException {
        this.db = db;
        this.mapper = mapper;
        try (var stream = new ClassPathResource("scenarios.json").getInputStream()) {
            mapper.readTree(stream).properties().forEach(entry ->
                scenes.put(entry.getKey(), entry.getValue().get("title").asString()));
        }
    }

    public static void main(String[] args) {
        SpringApplication.run(Reports.class, args);
    }

    record Submission(UUID id, String scene, String period, String source) {}
    record Review(String decision, String note) {}

    @GetMapping("/scenes")
    Map<String, String> scenes() { return scenes; }

    @GetMapping
    List<Map<String, Object>> recent() {
        return db.queryForList("""
            SELECT id, scene, period, source, state, created, attempts
            FROM report_jobs ORDER BY created DESC LIMIT 30
            """);
    }

    @GetMapping("/{id}")
    Map<String, Object> detail(@PathVariable UUID id) {
        var rows = db.queryForList("""
            SELECT id,scene,period,source,state,attempts,note,error,result::text AS result
            FROM report_jobs WHERE id=?
            """, id);
        if (rows.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        var row = rows.getFirst();
        if (row.get("result") instanceof String json) row.put("result", mapper.readTree(json));
        return row;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.ACCEPTED)
    Map<String, Object> submit(@RequestBody Submission body) {
        if (body.id == null || !scenes.containsKey(body.scene)
                || !("sample".equals(body.source) || "library".equals(body.source))
                || body.period == null || !body.period.matches("20[0-9]{2}-(0[1-9]|1[0-2])"))
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        db.update("""
            INSERT INTO report_jobs(id,scene,period,source,state) VALUES(?,?,?,?,'queued')
            ON CONFLICT (id) DO NOTHING
            """, body.id, body.scene, body.period, body.source);
        var row = detail(body.id);
        if (!body.scene.equals(row.get("scene")) || !body.period.equals(row.get("period"))
                || !body.source.equals(row.get("source")))
            throw new ResponseStatusException(HttpStatus.CONFLICT);
        return row;
    }

    @PostMapping("/{id}/review")
    Map<String, Object> review(@PathVariable UUID id, @RequestBody Review body) {
        String note = body.note == null ? "" : body.note.strip();
        if (!("approved".equals(body.decision) || "returned".equals(body.decision))
                || note.length() > 300 || ("returned".equals(body.decision) && note.isBlank()))
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        int count = db.update("""
            UPDATE report_jobs SET state=?,note=?,updated=now() WHERE id=? AND state='ready'
            """, body.decision, note, id);
        if (count != 1) throw new ResponseStatusException(HttpStatus.CONFLICT);
        return detail(id);
    }
}
