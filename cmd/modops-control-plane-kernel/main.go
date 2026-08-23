package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/controlplanekernel"
)

func main() {
	statePath := flag.String("state", "", "path to Event133 control-plane state JSON")
	tasksPath := flag.String("tasks", "", "path to Event133 task-set JSON")
	nowUnix := flag.Int64("now-unix", -1, "explicit unix timestamp used for lease-expiry evaluation")
	leaseOwnerToken := flag.String("lease-owner-token", "", "non-identifying opaque lease owner token")
	leaseTTL := flag.Int64("lease-ttl-seconds", 0, "proposed lease ttl in seconds")
	maxReadOnly := flag.Int("max-read-only", 0, "maximum read-only dispatch items")
	maxTasks := flag.Int("max-tasks", 0, "maximum accepted task count")
	maxFailures := flag.Int("max-failure-records", 0, "maximum accepted failure-cache record count")
	flag.Parse()

	if *statePath == "" || *tasksPath == "" || *nowUnix < 0 || *leaseOwnerToken == "" || *leaseTTL <= 0 || *maxReadOnly <= 0 || *maxTasks <= 0 || *maxFailures <= 0 {
		fmt.Fprintln(os.Stderr, "state, tasks, explicit time, opaque lease token, lease ttl, and all limits are required")
		os.Exit(2)
	}

	stateBytes, err := os.ReadFile(*statePath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read control-plane state document")
		os.Exit(1)
	}
	taskBytes, err := os.ReadFile(*tasksPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read control-plane task document")
		os.Exit(1)
	}

	decision, err := controlplanekernel.Build(stateBytes, taskBytes, controlplanekernel.Options{
		NowUnixSeconds:    *nowUnix,
		LeaseOwnerToken:   *leaseOwnerToken,
		LeaseTTLSeconds:   *leaseTTL,
		MaxReadOnly:       *maxReadOnly,
		MaxTasks:          *maxTasks,
		MaxFailureRecords: *maxFailures,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "control-plane decision failed: %v\n", err)
		os.Exit(1)
	}

	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(decision); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event133 control-plane decision")
		os.Exit(1)
	}
}
