package workflowacceptance

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func fixture() (Policy, Run, Job) {
	p := Policy{Repository: "example/project", Role: "implementation", Head: strings.Repeat("a", 40), CommitAt: "2025-01-01T00:00:09Z", ReceiptCreatedAt: "2025-01-01T00:00:14Z", EvaluationAt: "2025-01-01T00:00:20Z", Lanes: []Lane{{WorkflowID: 7, WorkflowPath: ".github/workflows/check.yml", WorkflowName: "Check", Event: "pull_request", Jobs: []string{"test"}}}}
	r := Run{ID: 10, Attempt: 1, WorkflowID: 7, Path: p.Lanes[0].WorkflowPath, Name: "Check", Event: "pull_request", Head: p.Head, Status: "completed", Conclusion: "success", Created: "2025-01-01T00:00:10Z", Started: "2025-01-01T00:00:11Z", Updated: "2025-01-01T00:00:13Z"}
	r.Repository.FullName = p.Repository
	j := Job{ID: 100, RunID: 10, Attempt: 1, Head: p.Head, Name: "test", Status: "completed", Conclusion: "success", RunnerID: 3, RunnerName: "synthetic", Started: r.Started, Completed: "2025-01-01T00:00:12Z", Steps: []Step{{Number: 1, Name: "setup", Status: "completed", Conclusion: "success", Started: r.Started, Completed: r.Started}, {Number: 17, Name: "test", Status: "completed", Conclusion: "success", Started: r.Started, Completed: "2025-01-01T00:00:12Z"}}}
	return p, r, j
}
func testClock() time.Time { t, _ := time.Parse(time.RFC3339, "2025-01-01T00:00:20Z"); return t }
func serverClient(t *testing.T, h http.HandlerFunc) *Client {
	t.Helper()
	server := httptest.NewServer(h)
	t.Cleanup(server.Close)
	return &Client{BaseURL: server.URL, Now: testClock, HTTP: server.Client()}
}
func fixtureHandler(r Run, jobs []Job) http.HandlerFunc {
	return func(w http.ResponseWriter, q *http.Request) {
		switch {
		case strings.Contains(q.URL.Path, "/workflows/"):
			_ = json.NewEncoder(w).Encode(map[string]any{"total_count": 1, "workflow_runs": []Run{r}})
		case strings.HasSuffix(q.URL.Path, "/jobs"):
			_ = json.NewEncoder(w).Encode(map[string]any{"total_count": len(jobs), "jobs": jobs})
		default:
			_ = json.NewEncoder(w).Encode(r)
		}
	}
}
func TestAcceptCompleteActionsShapeAndIndependentRole(t *testing.T) {
	p, r, j := fixture()
	c := serverClient(t, fixtureHandler(r, []Job{j}))
	result, err := c.Accept(context.Background(), p)
	if err != nil || result.Reason != "DEVELOPMENT_EVIDENCE_PASS" || result.FinalAcceptance || len(result.Lanes) != 1 || result.Lanes[0].SnapshotSHA256 == "" {
		t.Fatalf("%+v %v", result, err)
	}
	p.Role = "receipt"
	if _, err = c.Accept(context.Background(), p); err == nil {
		t.Fatal("implementation head chronology used as receipt")
	}
	p.CommitAt = "2025-01-01T00:00:09Z"
	p.ReceiptCreatedAt = "2025-01-01T00:00:08Z"
	if _, err = c.Accept(context.Background(), p); err != nil {
		t.Fatal(err)
	}
}
func TestLatestNeverSelectsSuccessFirst(t *testing.T) {
	tests := []struct {
		name   string
		change func(*Run, *Run, *Lane)
	}{
		{"new-failure", func(a, b *Run, l *Lane) { b.Conclusion = "failure" }},
		{"new-queued", func(a, b *Run, l *Lane) { b.Status = "queued"; b.Started = "" }},
		{"new-in-progress", func(a, b *Run, l *Lane) { b.Status = "in_progress"; b.Conclusion = "" }},
		{"old-ID-rerun", func(a, b *Run, l *Lane) { a.Attempt = 9; a.Started = "2025-01-01T00:00:19Z"; b.Conclusion = "failure" }},
		{"pinned-old-green", func(a, b *Run, l *Lane) { l.RunID = a.ID; b.Conclusion = "failure" }},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			p, a, j := fixture()
			b := a
			b.ID++
			b.Created = "2025-01-01T00:00:11Z"
			tt.change(&a, &b, &p.Lanes[0])
			selected, err := latest([]Run{b, a}, p, p.Lanes[0])
			if err == nil {
				j.RunID = b.ID
				_, err = qualify(selected, []Job{j}, p, p.Lanes[0])
			}
			if err == nil {
				t.Fatal("stale green passed")
			}
		})
	}
	p, a, _ := fixture()
	b := a
	b.ID++
	selected, err := latest([]Run{b, a}, p, p.Lanes[0])
	if err != nil || selected.ID != b.ID {
		t.Fatal("numeric tie order")
	}
	for _, status := range []string{"failure", "in_progress"} {
		a.Attempt = 2
		a.Conclusion = status
		p.Lanes[0].RunID = a.ID
		p.Lanes[0].RunAttempt = 1
		if _, err := latest([]Run{a}, p, p.Lanes[0]); err == nil {
			t.Fatal("stale attempt passed")
		}
	}
}
func TestLatestSelectsNewerSuccessAfterOlderFailure(t *testing.T) {
	p, older, j := fixture()
	older.Conclusion = "failure"
	newer := older
	newer.ID++
	newer.Conclusion = "success"
	newer.Created = "2025-01-01T00:00:11Z"
	newer.Started = "2025-01-01T00:00:12Z"
	newer.Updated = "2025-01-01T00:00:14Z"
	j.RunID = newer.ID
	j.Started = newer.Started
	j.Completed = "2025-01-01T00:00:13Z"
	j.Steps[0].Started, j.Steps[0].Completed = newer.Started, newer.Started
	j.Steps[1].Started, j.Steps[1].Completed = newer.Started, j.Completed

	selected, err := latest([]Run{older, newer}, p, p.Lanes[0])
	if err != nil || selected.ID != newer.ID {
		t.Fatalf("newer successful run was not selected: %+v %v", selected, err)
	}
	if _, err := qualify(selected, []Job{j}, p, p.Lanes[0]); err != nil {
		t.Fatalf("newer successful run did not qualify: %v", err)
	}
}

func TestRunIdentityAndTimestampFailures(t *testing.T) {
	cases := map[string]func(*Run){
		"id": func(r *Run) { r.ID = 0 }, "attempt": func(r *Run) { r.Attempt = 0 }, "sha": func(r *Run) { r.Head = strings.Repeat("b", 40) },
		"workflow-id": func(r *Run) { r.WorkflowID++ }, "workflow-path": func(r *Run) { r.Path = ".github/workflows/other.yml" }, "name": func(r *Run) { r.Name = "Other" }, "event": func(r *Run) { r.Event = "push" }, "repo": func(r *Run) { r.Repository.FullName = "other/project" },
		"created-null": func(r *Run) { r.Created = "" }, "created-before-commit": func(r *Run) { r.Created = "2025-01-01T00:00:08Z" }, "future-created": func(r *Run) { r.Created = "2025-01-01T00:00:21Z" },
		"started-null": func(r *Run) { r.Started = "" }, "updated-null": func(r *Run) { r.Updated = "" }, "no-zone": func(r *Run) { r.Started = "2025-01-01T00:00:11" }, "zero-time": func(r *Run) { r.Started = "0001-01-01T00:00:00Z" }, "reversed": func(r *Run) { r.Started = "2025-01-01T00:00:09Z" }, "future-update": func(r *Run) { r.Updated = "2025-01-01T00:00:21Z" }, "update-before-completion": func(r *Run) { r.Updated = r.Started }, "completed-failure": func(r *Run) { r.Conclusion = "failure" },
	}
	for name, change := range cases {
		t.Run(name, func(t *testing.T) {
			p, r, j := fixture()
			change(&r)
			_, err := latest([]Run{r}, p, p.Lanes[0])
			if err == nil {
				_, err = qualify(r, []Job{j}, p, p.Lanes[0])
			}
			if err == nil {
				t.Fatal("invalid run qualified")
			}
		})
	}
	p, r, j := fixture()
	r.Created = "2024-12-31T19:00:10-05:00"
	if _, err := latest([]Run{r}, p, p.Lanes[0]); err != nil {
		t.Fatal(err)
	}
	if _, err := qualify(r, []Job{j}, p, p.Lanes[0]); err != nil {
		t.Fatal(err)
	}
	if _, err := latest([]Run{r, r}, p, p.Lanes[0]); err == nil {
		t.Fatal("duplicate IDs")
	}
}
func TestJobStepAndReceiptChronologyFailures(t *testing.T) {
	cases := map[string]func(*Job){
		"id": func(j *Job) { j.ID = 0 }, "run": func(j *Job) { j.RunID++ }, "attempt": func(j *Job) { j.Attempt++ }, "head": func(j *Job) { j.Head = "" }, "name": func(j *Job) { j.Name = "other" }, "unassigned": func(j *Job) { j.RunnerID = 0 }, "runner-name": func(j *Job) { j.RunnerName = "" }, "startup": func(j *Job) { j.Steps = nil }, "skipped-job": func(j *Job) { j.Conclusion = "skipped" }, "queued-job": func(j *Job) { j.Status = "queued" },
		"job-null-start": func(j *Job) { j.Started = "" }, "job-null-end": func(j *Job) { j.Completed = "" }, "job-reversed": func(j *Job) { j.Completed = "2025-01-01T00:00:10Z" }, "job-future": func(j *Job) { j.Completed = "2025-01-01T00:00:21Z" },
		"skipped-step": func(j *Job) { j.Steps[0].Conclusion = "skipped" }, "step-pending": func(j *Job) { j.Steps[0].Status = "in_progress" }, "step-null": func(j *Job) { j.Steps[0].Completed = "" }, "step-number": func(j *Job) { j.Steps[0].Number = 17 }, "step-outside": func(j *Job) { j.Steps[0].Started = "2025-01-01T00:00:10Z" }, "step-reversed": func(j *Job) { j.Steps[1].Completed = "2025-01-01T00:00:10Z" },
	}
	for name, change := range cases {
		t.Run(name, func(t *testing.T) {
			p, r, j := fixture()
			change(&j)
			if _, err := qualify(r, []Job{j}, p, p.Lanes[0]); err == nil {
				t.Fatal("invalid job qualified")
			}
		})
	}
	p, r, j := fixture()
	for _, created := range []string{j.Completed, j.Started} {
		p.ReceiptCreatedAt = created
		if _, err := qualify(r, []Job{j}, p, p.Lanes[0]); err == nil {
			t.Fatal("receipt during implementation")
		}
	}
	p, r, j = fixture()
	p.Lanes[0].Jobs = append(p.Lanes[0].Jobs, "second")
	if _, err := qualify(r, []Job{j}, p, p.Lanes[0]); err == nil {
		t.Fatal("missing job")
	}
	if _, err := qualify(r, []Job{j, j}, p, p.Lanes[0]); err == nil {
		t.Fatal("duplicate job")
	}
}
func TestStrictPolicyAndAPIJSON(t *testing.T) {
	for _, data := range []string{`{"role":"receipt","role":"implementation"}`, `{"role":"receipt","ROLE":"implementation"}`, `{"a":{"b":1,"b":2}}`, `{"id":1.5}`, `{"id":9223372036854775808}`, `{"id":1} {}`, `null`, `{"id":1e3}`} {
		var r Run
		err := Decode([]byte(data), &r, false)
		if err == nil {
			t.Fatalf("accepted %s", data)
		}
	}
	var p Policy
	if Decode([]byte(`{"unknown":true}`), &p, true) == nil {
		t.Fatal("unknown policy")
	}
	valid, _, _ := fixture()
	encoded, _ := json.Marshal(valid)
	for name, data := range map[string][]byte{
		"wrong-case":   []byte(strings.Replace(string(encoded), `"role"`, `"Role"`, 1)),
		"invalid-utf8": append([]byte(`{"role":"`), append([]byte{0xff}, []byte(`"}`)...)...),
		"null-pin":     []byte(strings.Replace(string(encoded), `"workflow_id":7`, `"workflow_id":7,"run_id":null`, 1)),
		"zero-pin":     []byte(strings.Replace(string(encoded), `"workflow_id":7`, `"workflow_id":7,"run_id":0`, 1)),
	} {
		t.Run(name, func(t *testing.T) {
			var policy Policy
			if Decode(data, &policy, true) == nil {
				t.Fatal("invalid policy JSON accepted")
			}
		})
	}
	for name, change := range map[string]func(*Policy){"head": func(p *Policy) { p.Head = "abc" }, "clock-stale": func(p *Policy) { p.EvaluationAt = "2024-01-01T00:00:00Z" }, "role": func(p *Policy) { p.Role = "PASS" }, "duplicate-lane": func(p *Policy) { p.Lanes = append(p.Lanes, p.Lanes[0]) }, "duplicate-job": func(p *Policy) { p.Lanes[0].Jobs = []string{"test", "test"} }, "pin-attempt-only": func(p *Policy) { p.Lanes[0].RunAttempt = 1 }, "no-lanes": func(p *Policy) { p.Lanes = nil }} {
		t.Run(name, func(t *testing.T) {
			p, _, _ := fixture()
			change(&p)
			if p.Validate(testClock()) == nil {
				t.Fatal("bad policy")
			}
		})
	}
}
func TestPaginatedNewFailureAndCompleteness(t *testing.T) {
	p, r, j := fixture()
	var calls atomic.Int32
	c := serverClient(t, func(w http.ResponseWriter, q *http.Request) {
		if strings.Contains(q.URL.Path, "/workflows/") {
			calls.Add(1)
			if q.URL.Query().Get("page") == "1" {
				w.Header().Set("Link", fmt.Sprintf("<http://%s%s?event=pull_request&head_sha=%s&page=2&per_page=100>; rel=\"next\"", q.Host, q.URL.Path, p.Head))
				_ = json.NewEncoder(w).Encode(map[string]any{"total_count": 2, "workflow_runs": []Run{r}})
			} else {
				newer := r
				newer.ID++
				newer.Conclusion = "failure"
				_ = json.NewEncoder(w).Encode(map[string]any{"total_count": 2, "workflow_runs": []Run{newer}})
			}
			return
		}
		fixtureHandler(r, []Job{j})(w, q)
	})
	if _, err := c.Accept(context.Background(), p); err == nil || calls.Load() != 2 {
		t.Fatalf("page-two newer failure not discovered: %v", err)
	}
	for name, body := range map[string]string{"missing-count": `{"workflow_runs":[]}`, "null-count": `{"total_count":null,"workflow_runs":[]}`, "truncated": `{"total_count":1,"workflow_runs":[]}`, "cap": `{"total_count":1000,"workflow_runs":[]}`, "missing-items": `{"total_count":0}`, "duplicate-count": `{"total_count":0,"total_count":0,"workflow_runs":[]}`, "malformed": `{`} {
		t.Run(name, func(t *testing.T) {
			c := serverClient(t, func(w http.ResponseWriter, q *http.Request) { fmt.Fprint(w, body) })
			if _, err := c.Accept(context.Background(), p); err == nil {
				t.Fatal("bad pagination qualified")
			}
		})
	}
}
func TestCompleteShuffledRunAndJobPages(t *testing.T) {
	p, r, j := fixture()
	p.Lanes[0].Jobs = append(p.Lanes[0].Jobs, "second")
	p.Lanes[0].RunID = r.ID
	p.Lanes[0].RunAttempt = r.Attempt
	older := r
	older.ID--
	second := j
	second.ID++
	second.Name = "second"
	c := serverClient(t, func(w http.ResponseWriter, q *http.Request) {
		key := ""
		var item any
		page := q.URL.Query().Get("page")
		if strings.Contains(q.URL.Path, "/workflows/") {
			key = "workflow_runs"
			item = r
			if page == "2" {
				item = older
			}
		}
		if strings.HasSuffix(q.URL.Path, "/jobs") {
			key = "jobs"
			item = second
			if page == "2" {
				item = j
			}
		}
		if key == "" {
			_ = json.NewEncoder(w).Encode(r)
			return
		}
		if page == "1" {
			values := q.URL.Query()
			values.Set("page", "2")
			w.Header().Set("Link", fmt.Sprintf("<http://%s%s?%s>; rel=\"next\"", q.Host, q.URL.Path, values.Encode()))
		}
		_ = json.NewEncoder(w).Encode(map[string]any{"total_count": 2, key: []any{item}})
	})
	result, err := c.Accept(context.Background(), p)
	if err != nil || result.Reason != "DEVELOPMENT_EVIDENCE_PASS" {
		t.Fatalf("%+v %v", result, err)
	}
}

func TestPaginationLinksAndBudget(t *testing.T) {
	current := "https://api.example/repos/example/project/actions/runs?page=1&per_page=100"
	for _, link := range []string{`<https://evil.example/repos/example/project/actions/runs?page=2&per_page=100>; rel="next"`, `<https://api.example/repos/example/project/actions/runs?page=1&per_page=100>; rel="next"`, `<https://api.example/repos/example/project/actions/runs?page=3&per_page=100>; rel="next"`, `<https://api.example/repos/example/project/actions/runs?page=2&per_page=1>; rel="next"`, `garbage`} {
		h := http.Header{"Link": []string{link}}
		if _, err := nextPage(h, current, 1); err == nil {
			t.Fatalf("accepted link %s", link)
		}
	}
	c := serverClient(t, func(w http.ResponseWriter, q *http.Request) {
		page := q.URL.Query().Get("page")
		var n int
		fmt.Sscanf(page, "%d", &n)
		w.Header().Set("Link", fmt.Sprintf("<http://%s%s?page=%d&per_page=100>; rel=\"next\"", q.Host, q.URL.Path, n+1))
		fmt.Fprint(w, `{"total_count":999,"jobs":[{}]}`)
	})
	if _, _, err := c.list(context.Background(), "/repos/example/project/actions/runs", "jobs"); err == nil || err.Error() != "PAGINATION_BUDGET_EXHAUSTED" {
		t.Fatal(err)
	}
}

type failingBody struct{}

func (failingBody) Read([]byte) (int, error) { return 0, io.ErrUnexpectedEOF }
func (failingBody) Close() error             { return nil }

type roundTripFunc func(*http.Request) (*http.Response, error)

func (f roundTripFunc) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }
func TestPartialBodyTotalDeadlineAndCancellation(t *testing.T) {
	p, _, _ := fixture()
	c := &Client{BaseURL: "https://api.example", Now: testClock, HTTP: &http.Client{Transport: roundTripFunc(func(*http.Request) (*http.Response, error) {
		return &http.Response{StatusCode: 200, Body: failingBody{}, Header: http.Header{}}, nil
	})}}
	if _, err := c.Accept(context.Background(), p); err == nil || err.Error() != "API_BODY_INCOMPLETE" {
		t.Fatal(err)
	}
	c = serverClient(t, func(w http.ResponseWriter, r *http.Request) { <-r.Context().Done() })
	c.TotalTimeout = 20 * time.Millisecond
	start := time.Now()
	if _, err := c.Accept(context.Background(), p); err == nil || time.Since(start) > time.Second {
		t.Fatal("total deadline", err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, err := c.Accept(ctx, p); err == nil {
		t.Fatal("pre-canceled accepted")
	}
}

func TestHTTPFailureLimitsAndMutation(t *testing.T) {
	p, r, j := fixture()
	for _, status := range []int{301, 401, 403, 429, 500, 503} {
		t.Run(fmt.Sprint(status), func(t *testing.T) {
			c := serverClient(t, func(w http.ResponseWriter, q *http.Request) {
				w.Header().Set("Location", "https://example.invalid")
				w.WriteHeader(status)
				fmt.Fprint(w, `{"conclusion":"success"}`)
			})
			if _, err := c.Accept(context.Background(), p); err == nil {
				t.Fatal("HTTP failure accepted")
			}
		})
	}
	t.Run("body-limit", func(t *testing.T) {
		c := serverClient(t, func(w http.ResponseWriter, q *http.Request) { fmt.Fprint(w, strings.Repeat(" ", maxBody+1)) })
		if _, err := c.Accept(context.Background(), p); err == nil {
			t.Fatal("body limit")
		}
	})
	t.Run("request-timeout", func(t *testing.T) {
		c := serverClient(t, func(w http.ResponseWriter, q *http.Request) { <-q.Context().Done() })
		c.RequestTimeout = 20 * time.Millisecond
		start := time.Now()
		if _, err := c.Accept(context.Background(), p); err == nil || time.Since(start) > time.Second {
			t.Fatal("unbounded request", err)
		}
	})
	for _, kind := range []string{"detail-id", "detail-attempt", "final-status", "final-updated", "final-job"} {
		t.Run(kind, func(t *testing.T) {
			var discoveries atomic.Int32
			c := serverClient(t, func(w http.ResponseWriter, q *http.Request) {
				copyRun := r
				copyJobs := []Job{j}
				isList := strings.Contains(q.URL.Path, "/workflows/")
				if isList {
					discoveries.Add(1)
				}
				if kind == "detail-id" && !isList {
					copyRun.ID++
				}
				if kind == "detail-attempt" && strings.Contains(q.URL.Path, "/attempts/") {
					copyRun.Attempt++
				}
				if discoveries.Load() > 1 {
					if kind == "final-status" {
						copyRun.Conclusion = "failure"
					}
					if kind == "final-updated" {
						copyRun.Updated = "2025-01-01T00:00:14Z"
					}
					if kind == "final-job" {
						copyJobs[0].Completed = "2025-01-01T00:00:13Z"
					}
				}
				fixtureHandler(copyRun, copyJobs)(w, q)
			})
			if _, err := c.Accept(context.Background(), p); err == nil {
				t.Fatal("mutation accepted")
			}
		})
	}
}

// Exercise the real HTTP decoder, including missing/null metadata and ordinary
// additional API fields. Each endpoint has its own stable observation/counter.
func endpointFixtureClient(t *testing.T, mutate func(string, int32, map[string]any)) *Client {
	t.Helper()
	_, r, j := fixture()
	var visits [3]atomic.Int32
	return serverClient(t, func(w http.ResponseWriter, q *http.Request) {
		if strings.HasSuffix(q.URL.Path, "/jobs") {
			fixtureHandler(r, []Job{j})(w, q)
			return
		}
		endpoint, index := "detail", 1
		if strings.Contains(q.URL.Path, "/workflows/") {
			endpoint, index = "discovery", 0
		} else if strings.Contains(q.URL.Path, "/attempts/") {
			endpoint, index = "attempt", 2
		}
		data, _ := json.Marshal(r)
		var observation map[string]any
		_ = json.Unmarshal(data, &observation)
		observation["updated_at"] = fmt.Sprintf("2025-01-01T00:00:%02dZ", 12+index)
		observation["ordinary_extra_api_field"] = "not modeled"
		visit := visits[index].Add(1)
		if mutate != nil {
			mutate(endpoint, visit, observation)
		}
		if endpoint == "discovery" {
			_ = json.NewEncoder(w).Encode(map[string]any{"total_count": 1, "workflow_runs": []any{observation}})
		} else {
			_ = json.NewEncoder(w).Encode(observation)
		}
	})
}

func TestAcceptStableEndpointUpdateSkewBindsCompleteModeledObservations(t *testing.T) {
	p, _, j := fixture()
	c := endpointFixtureClient(t, nil)
	initial, completion, err := c.snapshot(context.Background(), p, p.Lanes[0])
	if err != nil {
		t.Fatal(err)
	}
	if initial.Discovery.Updated != "2025-01-01T00:00:12Z" || initial.Run.Updated != "2025-01-01T00:00:13Z" || initial.Attempt.Updated != "2025-01-01T00:00:14Z" || len(initial.Runs) != 1 || initial.Runs[0] != initial.Discovery || len(initial.Jobs) != 1 || len(initial.Jobs[0].Steps) != 2 {
		t.Fatalf("lost complete modeled endpoint observations: %+v", initial)
	}
	if completion.Format(time.RFC3339) != j.Completed {
		t.Fatal("metadata substituted for real completion")
	}
	for _, pages := range []pagination{initial.RunPagination, initial.JobPagination} {
		if len(pages) != 1 || pages[0] != (paginationPage{TotalCount: 1, ItemCount: 1, HasNext: false}) {
			t.Fatalf("pagination completeness not bound: %+v", pages)
		}
	}
	result, err := c.Accept(context.Background(), p)
	if err != nil || result.Reason != "DEVELOPMENT_EVIDENCE_PASS" || result.FinalAcceptance || len(result.Lanes) != 1 || result.Lanes[0].SnapshotSHA256 != initial.digest() {
		t.Fatalf("stable three-distinct metadata skew: %+v %v", result, err)
	}
	for _, endpoint := range []string{"discovery", "detail", "attempt"} {
		t.Run(endpoint+"-digest", func(t *testing.T) {
			changed := endpointFixtureClient(t, func(name string, _ int32, observation map[string]any) {
				if name == endpoint {
					// Update metadata can postdate the receipt; actual completion cannot.
					observation["updated_at"] = "2025-01-01T00:00:18Z"
				}
			})
			result, err := changed.Accept(context.Background(), p)
			if err != nil || len(result.Lanes) != 1 || result.Lanes[0].SnapshotSHA256 == initial.digest() {
				t.Fatalf("endpoint metadata omitted from digest: %+v %v", result, err)
			}
		})
	}
}

func TestAcceptEachEndpointUpdateEnvelopeFailures(t *testing.T) {
	p, _, _ := fixture()
	cases := []struct {
		name, reason string
		value        any
	}{
		{"missing", "TIMESTAMP_INVALID", nil},
		{"null", "TIMESTAMP_INVALID", nil},
		{"empty", "TIMESTAMP_INVALID", ""},
		{"malformed", "TIMESTAMP_INVALID", "01/01/2025 00:00:14"},
		{"before-created", "RUN_TIME_REVERSED_OR_FUTURE", "2025-01-01T00:00:09Z"},
		{"before-start", "RUN_TIME_REVERSED_OR_FUTURE", "2025-01-01T00:00:10Z"},
		{"before-job-completion", "JOB_TIME_INVALID", "2025-01-01T00:00:11Z"},
		{"future", "RUN_TIME_REVERSED_OR_FUTURE", "2025-01-01T00:00:21Z"},
	}
	for _, endpoint := range []string{"discovery", "detail", "attempt"} {
		for _, tt := range cases {
			t.Run(endpoint+"/"+tt.name, func(t *testing.T) {
				c := endpointFixtureClient(t, func(name string, _ int32, observation map[string]any) {
					if name == endpoint {
						observation["updated_at"] = tt.value
						if tt.name == "missing" {
							delete(observation, "updated_at")
						}
					}
				})
				result, err := c.Accept(context.Background(), p)
				if err == nil || err.Error() != tt.reason || result.FinalAcceptance || len(result.Lanes) != 0 {
					t.Fatalf("invalid endpoint envelope: %+v %v", result, err)
				}
			})
		}
	}
}

func TestAcceptEndpointUpdateOnlyTOCTOU(t *testing.T) {
	p, _, _ := fixture()
	for _, endpoint := range []string{"discovery", "detail", "attempt"} {
		t.Run(endpoint, func(t *testing.T) {
			c := endpointFixtureClient(t, func(name string, visit int32, observation map[string]any) {
				if name == endpoint && visit > 1 {
					observation["updated_at"] = "2025-01-01T00:00:15Z"
				}
			})
			result, err := c.Accept(context.Background(), p)
			if err == nil || err.Error() != "EVIDENCE_CHANGED_DURING_VALIDATION" || result.FinalAcceptance || len(result.Lanes) != 0 {
				t.Fatalf("within-endpoint metadata change: %+v %v", result, err)
			}
		})
	}
}

func TestAcceptEveryNonUpdatedEndpointFieldMustMatch(t *testing.T) {
	p, _, _ := fixture()
	changes := map[string]any{
		"id": 11, "run_attempt": 2, "workflow_id": 8, "path": ".github/workflows/other.yml", "name": "Other", "event": "push",
		"head_sha": strings.Repeat("b", 40), "repository": map[string]any{"full_name": "other/project"},
		"status": "in_progress", "conclusion": "failure", "created_at": "2025-01-01T00:00:09Z", "run_started_at": "2025-01-01T00:00:10Z",
	}
	for _, endpoint := range []string{"discovery", "detail", "attempt"} {
		for field, value := range changes {
			t.Run(endpoint+"/"+field, func(t *testing.T) {
				c := endpointFixtureClient(t, func(name string, _ int32, observation map[string]any) {
					if name == endpoint {
						observation[field] = value
					}
				})
				if _, err := c.Accept(context.Background(), p); err == nil {
					t.Fatal("true identity/status/creation/start mismatch admitted")
				}
			})
		}
	}
}

func TestAcceptSkewCannotBypassLatestRunOrAttemptPin(t *testing.T) {
	for _, kind := range []string{"stale-run", "stale-attempt"} {
		t.Run(kind, func(t *testing.T) {
			p, r, _ := fixture()
			p.Lanes[0].RunID = r.ID
			p.Lanes[0].RunAttempt = r.Attempt
			c := endpointFixtureClient(t, func(_ string, _ int32, observation map[string]any) {
				if kind == "stale-run" {
					observation["id"] = r.ID + 1
				} else {
					observation["run_attempt"] = r.Attempt + 1
				}
			})
			if _, err := c.Accept(context.Background(), p); err == nil || err.Error() != "PIN_NOT_AUTHORITATIVE_LATEST" {
				t.Fatalf("stale pin bypass: %v", err)
			}
		})
	}
}

func TestAcceptAllDiscoveredRunsAndPaginationStateRemainBound(t *testing.T) {
	for _, kind := range []string{"older-run-update", "run-pagination", "job-pagination"} {
		t.Run(kind, func(t *testing.T) {
			p, r, j := fixture()
			older := r
			older.ID--
			second := j
			second.ID++
			second.Name = "second"
			p.Lanes[0].Jobs = append(p.Lanes[0].Jobs, second.Name)
			var discoveries atomic.Int32
			c := serverClient(t, func(w http.ResponseWriter, q *http.Request) {
				key := ""
				var items []any
				if strings.Contains(q.URL.Path, "/workflows/") {
					if q.URL.Query().Get("page") == "1" {
						discoveries.Add(1)
					}
					copyOlder := older
					if kind == "older-run-update" && discoveries.Load() > 1 {
						copyOlder.Updated = "2025-01-01T00:00:14Z"
					}
					key, items = "workflow_runs", []any{r, copyOlder}
				} else if strings.HasSuffix(q.URL.Path, "/jobs") {
					key, items = "jobs", []any{j, second}
				}
				if key == "" {
					_ = json.NewEncoder(w).Encode(r)
					return
				}
				if discoveries.Load() > 1 && ((kind == "run-pagination" && key == "workflow_runs") || (kind == "job-pagination" && key == "jobs")) {
					if q.URL.Query().Get("page") == "1" {
						values := q.URL.Query()
						values.Set("page", "2")
						w.Header().Set("Link", fmt.Sprintf("<http://%s%s?%s>; rel=\"next\"", q.Host, q.URL.Path, values.Encode()))
						items = items[:1]
					} else {
						items = items[1:]
					}
				}
				_ = json.NewEncoder(w).Encode(map[string]any{"total_count": 2, key: items})
			})
			if _, err := c.Accept(context.Background(), p); err == nil || err.Error() != "EVIDENCE_CHANGED_DURING_VALIDATION" {
				t.Fatalf("modeled discovery/completeness drift: %v", err)
			}
		})
	}
}
