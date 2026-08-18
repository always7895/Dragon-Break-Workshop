package modlistplanner

import (
	"errors"
	"testing"
)

func TestAggregateCPULoadBudgetFailsClosed(t *testing.T) {
	catalog := syntheticCatalog(3)
	for i := range catalog.Candidates {
		catalog.Candidates[i].CPULoadWeight = 1000
	}
	_, err := Plan(testHardware(4), catalog, Request{
		SchemaVersion:     RequestSchemaVersion,
		Mode:              ModeUserScale,
		TargetEnabledMods: 3,
		FullPluginBudget:  10,
		LightPluginBudget: 10,
	})
	if err == nil || !errors.Is(err, ErrPlanInfeasible) {
		t.Fatalf("expected CPU-budget infeasibility, got %v", err)
	}
}

func TestCPUWeightBudgetScalesWithDetectedWorkers(t *testing.T) {
	proposal, err := Plan(testHardware(8), syntheticCatalog(1), Request{
		SchemaVersion:     RequestSchemaVersion,
		Mode:              ModeUserScale,
		TargetEnabledMods: 1,
		FullPluginBudget:  10,
		LightPluginBudget: 10,
	})
	if err != nil {
		t.Fatal(err)
	}
	if proposal.CPUWeightBudget != 6000 {
		t.Fatalf("expected 6000 CPU weight budget from six planner workers, got %d", proposal.CPUWeightBudget)
	}
}
