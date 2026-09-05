package procctl

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"testing"
	"time"
	"unicode/utf8"
)

// This helper is the only executable launched by capture tests. It never
// discovers or invokes any installed application or hardware probe.
func TestCaptureChild(t *testing.T) {
	start := -1
	for i, arg := range os.Args {
		if arg == "--capture-child" {
			start = i + 1
			break
		}
	}
	if start < 0 {
		return
	}
	mode := os.Args[start]
	args := os.Args[start+1:]
	switch mode {
	case "echo":
		path, _ := os.Executable()
		_ = json.NewEncoder(os.Stdout).Encode(struct {
			Executable string
			Arguments  []string
		}{path, args})
		fmt.Fprint(os.Stderr, "diagnostic")
	case "raw-invalid", "raw-split", "raw-unicode", "raw-invalid-nonzero":
		data := []byte{0xff}
		if mode == "raw-split" {
			data = []byte("A€")
		} else if mode == "raw-unicode" {
			data = []byte("A€日本語😀")
		}
		stream := os.Stdout
		if args[0] == "stderr" {
			stream = os.Stderr
		}
		_, _ = stream.Write(data)
		if mode == "raw-invalid-nonzero" {
			os.Exit(7)
		}
	case "nonzero":
		fmt.Fprint(os.Stdout, "partial success text")
		fmt.Fprint(os.Stderr, "failure")
		os.Exit(7)
	case "sleep":
		time.Sleep(time.Minute)
	case "stdout":
		for i := 0; i < 10000; i++ {
			fmt.Fprint(os.Stdout, strings.Repeat("x", 1024))
		}
	case "stderr":
		for i := 0; i < 10000; i++ {
			fmt.Fprint(os.Stderr, strings.Repeat("y", 1024))
		}
	case "both":
		var wg sync.WaitGroup
		wg.Add(2)
		go func() {
			defer wg.Done()
			for i := 0; i < 10000; i++ {
				fmt.Fprint(os.Stdout, strings.Repeat("x", 1024))
			}
		}()
		go func() {
			defer wg.Done()
			for i := 0; i < 10000; i++ {
				fmt.Fprint(os.Stderr, strings.Repeat("y", 1024))
			}
		}()
		wg.Wait()
	case "descendant":
		path, _ := os.Executable()
		cmd := exec.Command(path, "-test.run=^TestCaptureChild$", "--", "--capture-child", "sleep")
		cmd.Stdout = os.Stdout
		cmd.Stderr = os.Stderr
		if cmd.Start() != nil {
			os.Exit(8)
		}
	default:
		os.Exit(9)
	}
	os.Exit(0)
}
func childOptions(t *testing.T, mode string) CaptureOptions {
	t.Helper()
	path, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	return CaptureOptions{Executable: path, Arguments: []string{"-test.run=^TestCaptureChild$", "--", "--capture-child", mode}, Timeout: 2 * time.Second, StdoutLimit: 4096, StderrLimit: 4096}
}
func TestCaptureOwnedLifecycle(t *testing.T) {
	if runtime.GOOS != "windows" {
		t.Skip("successor containment is Windows only")
	}
	for _, tt := range []struct {
		mode, reason string
		code         int
	}{{"echo", "PASS", 0}, {"nonzero", "NONZERO_EXIT", 7}, {"sleep", "DEADLINE_EXCEEDED", -1}, {"stdout", "STDOUT_LIMIT", -1}, {"stderr", "STDERR_LIMIT", -1}, {"both", "LIMIT", -1}, {"descendant", "CLEANUP_UNPROVEN", 0}} {
		t.Run(tt.mode, func(t *testing.T) {
			o := childOptions(t, tt.mode)
			if tt.mode == "sleep" {
				o.Timeout = 100 * time.Millisecond
			}
			begin := time.Now()
			r := Capture(context.Background(), o)
			if tt.reason == "LIMIT" {
				if r.Reason != "STDOUT_LIMIT" && r.Reason != "STDERR_LIMIT" {
					t.Fatalf("%+v", r)
				}
			} else if r.Reason != tt.reason {
				t.Fatalf("%+v", r)
			}
			if !r.ProcessTreeClean || !r.Started || len(r.Stdout) > o.StdoutLimit || len(r.Stderr) > o.StderrLimit || time.Since(begin) > o.Timeout+4*time.Second {
				t.Fatalf("lifecycle/limits: %+v", r)
			}
			if tt.code >= 0 && r.ExitCode != tt.code {
				t.Fatal(r.ExitCode)
			}
			if tt.mode == "echo" && (r.Stderr != "diagnostic" || !strings.Contains(r.Stdout, "Executable")) {
				t.Fatal("streams lost")
			}
		})
	}
}
func TestCapturePreCanceledMissingAndOwnedOnly(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	r := Capture(ctx, childOptions(t, "echo"))
	if r.Reason != "CANCELED" || r.Started {
		t.Fatal(r)
	}
	o := childOptions(t, "echo")
	o.Executable = filepath.Join(t.TempDir(), "absent.exe")
	if r = Capture(context.Background(), o); r.Reason != "START_FAILED" || r.Started {
		t.Fatal(r)
	}
	if runtime.GOOS != "windows" {
		return
	}
	sentinel := exec.Command(childOptions(t, "sleep").Executable, "-test.run=^TestCaptureChild$", "--", "--capture-child", "sleep")
	if err := sentinel.Start(); err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() { done <- sentinel.Wait() }()
	defer func() {
		_ = sentinel.Process.Kill()
		select {
		case <-done:
		case <-time.After(2 * time.Second):
			t.Error("test-owned sentinel cleanup failed")
		}
	}()
	o = childOptions(t, "sleep")
	o.Timeout = 100 * time.Millisecond
	r = Capture(context.Background(), o)
	if r.Reason != "DEADLINE_EXCEEDED" {
		t.Fatal(r)
	}
	select {
	case err := <-done:
		t.Fatalf("unrelated-to-capture test sentinel terminated: %v", err)
	default:
	}
}
func TestCapturePATHSpacesAndArguments(t *testing.T) {
	if runtime.GOOS != "windows" {
		t.Skip("Windows quoting/containment")
	}
	original := childOptions(t, "echo")
	data, err := os.ReadFile(original.Executable)
	if err != nil {
		t.Fatal(err)
	}
	root := t.TempDir()
	paths := []string{filepath.Join(root, "first applications"), filepath.Join(root, "second applications")}
	for _, dir := range paths {
		if err := os.Mkdir(dir, 0700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(dir, "synthetic-child.exe"), data, 0700); err != nil {
			t.Fatal(err)
		}
	}
	t.Setenv("PATH", strings.Join(paths, string(os.PathListSeparator))+string(os.PathListSeparator)+os.Getenv("PATH"))
	args := []string{"", "with spaces", `a"b`, `tail\`, `two\\"quotes`, "日本語"}
	for _, name := range []string{"synthetic-child.exe", filepath.Join(paths[1], "synthetic-child.exe")} {
		o := original
		o.Executable = name
		o.Arguments = append(append([]string{}, original.Arguments...), args...)
		r := Capture(context.Background(), o)
		if r.Reason != "PASS" {
			t.Fatal(r)
		}
		var response struct {
			Executable string
			Arguments  []string
		}
		if json.Unmarshal([]byte(r.Stdout), &response) != nil {
			t.Fatal(r.Stdout)
		}
		want := filepath.Join(paths[0], "synthetic-child.exe")
		if filepath.IsAbs(name) {
			want = name
		}
		if !strings.EqualFold(response.Executable, want) || strings.Join(response.Arguments, "|") != strings.Join(args, "|") {
			t.Fatalf("resolution/quoting: %+v", response)
		}
	}
}
func TestCaptureBufferConcurrentBound(t *testing.T) {
	b := &captureBuffer{limit: 10}
	var wg sync.WaitGroup
	for i := 0; i < 2; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for n := 0; n < 100; n++ {
				_, _ = b.Write([]byte("abc"))
			}
		}()
	}
	wg.Wait()
	value, overflow, valid := b.value()
	if len(value) != 10 || !overflow || !valid {
		t.Fatal("unbounded stream")
	}
}

func TestCaptureBufferUTF8Contract(t *testing.T) {
	for _, tt := range []struct {
		name            string
		data            []byte
		limit           int
		want            string
		valid, overflow bool
	}{
		{"invalid", []byte{0xff}, 1, "", false, false},
		{"truncated-input", []byte{0xe2, 0x82}, 2, "", false, false},
		{"cut-codepoint", []byte("A€"), 2, "", false, true},
		{"valid-unicode", []byte("A€日本語😀"), len("A€日本語😀"), "A€日本語😀", true, false},
		{"whole-codepoint-cap", []byte("€A"), 3, "€", true, true},
	} {
		t.Run(tt.name, func(t *testing.T) {
			b := &captureBuffer{limit: tt.limit}
			// Separate writes can split a valid codepoint; decode only at return.
			for _, v := range tt.data {
				_, _ = b.Write([]byte{v})
			}
			text, overflow, valid := b.value()
			if text != tt.want || valid != tt.valid || overflow != tt.overflow || len(text) > tt.limit || !utf8.ValidString(text) {
				t.Fatalf("text=%q valid=%v overflow=%v", text, valid, overflow)
			}
			assertCaptureJSONText(t, CaptureReport{Stdout: text, Stderr: text, StdoutUTF8Valid: valid, StderrUTF8Valid: valid}, tt.limit)
		})
	}
}

func assertCaptureJSONText(t *testing.T, r CaptureReport, limit int) {
	t.Helper()
	data, err := json.Marshal(r)
	if err != nil {
		t.Fatal(err)
	}
	var decoded CaptureReport
	if err := json.Unmarshal(data, &decoded); err != nil {
		t.Fatal(err)
	}
	if decoded != r || !utf8.ValidString(decoded.Stdout) || !utf8.ValidString(decoded.Stderr) || len(decoded.Stdout) > limit || len(decoded.Stderr) > limit {
		t.Fatalf("JSON changed or expanded output: original=%+v decoded=%+v", r, decoded)
	}
}

func TestCaptureUTF8BothStreams(t *testing.T) {
	if runtime.GOOS != "windows" {
		t.Skip("Windows containment")
	}
	for _, stream := range []string{"stdout", "stderr"} {
		for _, tt := range []struct {
			mode, reason, text string
			limit              int
			valid              bool
		}{
			{"raw-invalid", strings.ToUpper(stream) + "_INVALID_UTF8", "", 1, false},
			{"raw-split", strings.ToUpper(stream) + "_LIMIT", "", 2, false},
			{"raw-unicode", "PASS", "A€日本語😀", len("A€日本語😀"), true},
			{"raw-invalid-nonzero", "NONZERO_EXIT", "", 1, false},
		} {
			t.Run(stream+"/"+tt.mode, func(t *testing.T) {
				o := childOptions(t, tt.mode)
				o.Arguments = append(o.Arguments, stream)
				o.StdoutLimit, o.StderrLimit = tt.limit, tt.limit
				r := Capture(context.Background(), o)
				text, valid, other, otherValid := r.Stdout, r.StdoutUTF8Valid, r.Stderr, r.StderrUTF8Valid
				if stream == "stderr" {
					text, valid, other, otherValid = r.Stderr, r.StderrUTF8Valid, r.Stdout, r.StdoutUTF8Valid
				}
				if r.Reason != tt.reason || text != tt.text || valid != tt.valid || other != "" || !otherValid || !r.Started || !r.ProcessTreeClean {
					t.Fatalf("encoding contract: %+v", r)
				}
				assertCaptureJSONText(t, r, tt.limit)
			})
		}
	}
}
