package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/modlistplanner"
)

const (
	DetailedResourceEvidenceSchemaVersion   = "modops.event142-detailed-resource-evidence.v1"
	HardwarePressureEvidenceSchemaVersion   = "modops.event142-hardware-pressure-evidence.v1"
	PressureBoundExpansionPlanSchemaVersion = "modops.event142-pressure-bound-expansion-plan.v1"

	ResourceEvidenceMethodStaticReview    = "reviewed_static_estimate"
	ResourceEvidenceMethodToolObservation = "reviewed_read_only_tool_observation"

	HardwarePressureBasisReadOnlyInventory = "read_only_inventory_conservative"
	HardwarePressureBasisSynthetic         = "synthetic_conservative"
)

type SceneResidencyBreakdown struct {
	TextureBytes         uint64 `json:"texture_bytes"`
	MeshBytes            uint64 `json:"mesh_bytes"`
	AnimationBytes       uint64 `json:"animation_bytes"`
	AudioBytes           uint64 `json:"audio_bytes"`
	ScriptAndDataBytes   uint64 `json:"script_and_data_bytes"`
	GeneratedOutputBytes uint64 `json:"generated_output_bytes"`
	OtherReviewedBytes   uint64 `json:"other_reviewed_bytes"`
}

type ShaderCacheBreakdown struct {
	PipelineCacheBytes  uint64 `json:"pipeline_cache_bytes"`
	CompiledShaderBytes uint64 `json:"compiled_shader_bytes"`
	OtherReviewedBytes  uint64 `json:"other_reviewed_bytes"`
}

type VisualVRAMBreakdown struct {
	TextureBytes          uint64 `json:"texture_bytes"`
	GeometryBytes         uint64 `json:"geometry_bytes"`
	RenderTargetBytes     uint64 `json:"render_target_bytes"`
	ShaderWorkingSetBytes uint64 `json:"shader_working_set_bytes"`
	OtherReviewedBytes    uint64 `json:"other_reviewed_bytes"`
}

type DetailedResourceEvidence struct {
	SchemaVersion             string                  `json:"schema_version"`
	CandidateID               string                  `json:"candidate_id"`
	AggregateEvidenceSHA256   string                  `json:"aggregate_evidence_sha256"`
	EvidenceMethod            string                  `json:"evidence_method"`
	SceneResidency            SceneResidencyBreakdown `json:"scene_residency"`
	ShaderCache               ShaderCacheBreakdown    `json:"shader_cache"`
	VisualVRAM                VisualVRAMBreakdown     `json:"visual_vram"`
	EvidenceComplete          bool                    `json:"evidence_complete"`
	UnknownComponentsPresent  bool                    `json:"unknown_components_present"`
	RuntimeBenchmarkPerformed bool                    `json:"runtime_benchmark_performed"`
	ProviderTrustState        string                  `json:"provider_trust_state"`
	ObservedUnix              int64                   `json:"observed_unix"`
	TTLSeconds                int64                   `json:"ttl_seconds"`
	ReviewEvidenceSHA256      string                  `json:"review_evidence_sha256"`
	Reviewed                  bool                    `json:"reviewed"`
	DetailSHA256              string                  `json:"detail_sha256"`
}

type HardwarePressureEvidence struct {
	SchemaVersion                         string `json:"schema_version"`
	HardwareProfileSHA256                 string `json:"hardware_profile_sha256"`
	CapacityBasis                         string `json:"capacity_basis"`
	PhysicalMemoryBytes                   uint64 `json:"physical_memory_bytes"`
	ReservedSystemMemoryBytes             uint64 `json:"reserved_system_memory_bytes"`
	RequiredSystemMemoryHeadroomBytes     uint64 `json:"required_system_memory_headroom_bytes"`
	DedicatedVRAMBytes                    uint64 `json:"dedicated_vram_bytes"`
	ReservedVRAMBytes                     uint64 `json:"reserved_vram_bytes"`
	RequiredVRAMHeadroomBytes             uint64 `json:"required_vram_headroom_bytes"`
	ShaderCacheStorageCapacityBytes       uint64 `json:"shader_cache_storage_capacity_bytes"`
	ReservedShaderCacheStorageBytes       uint64 `json:"reserved_shader_cache_storage_bytes"`
	RequiredShaderCacheHeadroomBytes      uint64 `json:"required_shader_cache_headroom_bytes"`
	SceneResidencyBudgetBytes             uint64 `json:"scene_residency_budget_bytes"`
	ShaderCacheBudgetBytes                uint64 `json:"shader_cache_budget_bytes"`
	VisualProfileVRAMBudgetBytes          uint64 `json:"visual_profile_vram_budget_bytes"`
	EvidenceComplete                      bool   `json:"evidence_complete"`
	InventoryReadOnly                     bool   `json:"inventory_read_only"`
	RuntimeBenchmarkPerformed             bool   `json:"runtime_benchmark_performed"`
	ProviderTrustState                    string `json:"provider_trust_state"`
	ObservedUnix                          int64  `json:"observed_unix"`
	TTLSeconds                            int64  `json:"ttl_seconds"`
	EvidenceSHA256                        string `json:"evidence_sha256"`
	Reviewed                              bool   `json:"reviewed"`
	ProposalOnly                          bool   `json:"proposal_only"`
	RealRuntimeQualificationClaimed       bool   `json:"real_runtime_qualification_claimed"`
	SyntheticCapacityQualificationClaimed bool   `json:"synthetic_capacity_qualification_claimed"`
	PressureSHA256                        string `json:"pressure_sha256"`
}

type PressureBoundExpansionPlan struct {
	SchemaVersion                          string        `json:"schema_version"`
	ExpansionPlan                          ExpansionPlan `json:"expansion_plan"`
	HardwarePressureSHA256                 string        `json:"hardware_pressure_sha256"`
	DetailedResourceEvidenceSetSHA256      string        `json:"detailed_resource_evidence_set_sha256"`
	SceneResidencyModelComplete            bool          `json:"scene_residency_model_complete"`
	ShaderCacheCostModelComplete           bool          `json:"shader_cache_cost_model_complete"`
	VisualProfileVRAMCostModelComplete     bool          `json:"visual_profile_vram_cost_model_complete"`
	EvidenceComplete                       bool          `json:"evidence_complete"`
	ProposalOnly                           bool          `json:"proposal_only"`
	RealRuntimeQualificationClaimed        bool          `json:"real_runtime_qualification_claimed"`
	SyntheticCapacityQualificationClaimed  bool          `json:"synthetic_capacity_qualification_claimed"`
	RuntimeSupervisorIntegrationAuthorized bool          `json:"runtime_supervisor_integration_authorized"`
	PlanSHA256                             string        `json:"plan_sha256"`
}

// PlanExpansionDeltaStrictWithPressure validates a complete detailed resource
// decomposition and a conservative hardware-pressure envelope before invoking
// the bounded Event142 solver. The resulting wrapper binds the selected plan to
// both evidence identities without converting the model into runtime capacity
// qualification.
func PlanExpansionDeltaStrictWithPressure(ontology FeatureOntology, foundation FoundationReference, baseline BaselineSetGraph, catalog modlistplanner.Catalog, adaptive []modlistplanner.AdaptiveEvidence, resources []ResourceEvidence, detailed []DetailedResourceEvidence, pressure HardwarePressureEvidence, replacements ReplacementSetGraph, request ExpansionRequest) (PressureBoundExpansionPlan, error) {
	if err := validateEvent141InputSurface(catalog, adaptive); err != nil {
		return PressureBoundExpansionPlan{}, err
	}
	_, _, resourcesByID, err := normalizeInputs(catalog, adaptive, resources, request.EvaluationUnix)
	if err != nil {
		return PressureBoundExpansionPlan{}, err
	}
	pressureSHA, err := validateHardwarePressureEvidence(pressure, baseline, request)
	if err != nil {
		return PressureBoundExpansionPlan{}, fmt.Errorf("hardware pressure evidence: %w", err)
	}
	detailSetSHA, err := validateDetailedResourceEvidenceSet(detailed, resourcesByID, request.EvaluationUnix)
	if err != nil {
		return PressureBoundExpansionPlan{}, fmt.Errorf("detailed resource evidence: %w", err)
	}

	plan, planErr := PlanExpansionDeltaBounded(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if plan.SchemaVersion == "" {
		return PressureBoundExpansionPlan{}, planErr
	}
	wrapped := PressureBoundExpansionPlan{
		SchemaVersion:                          PressureBoundExpansionPlanSchemaVersion,
		ExpansionPlan:                          plan,
		HardwarePressureSHA256:                 pressureSHA,
		DetailedResourceEvidenceSetSHA256:      detailSetSHA,
		SceneResidencyModelComplete:            true,
		ShaderCacheCostModelComplete:           true,
		VisualProfileVRAMCostModelComplete:     true,
		EvidenceComplete:                       true,
		ProposalOnly:                           true,
		RealRuntimeQualificationClaimed:        false,
		SyntheticCapacityQualificationClaimed:  false,
		RuntimeSupervisorIntegrationAuthorized: false,
	}
	wrapped.PlanSHA256 = pressureBoundExpansionPlanIdentity(wrapped)
	return wrapped, planErr
}

func validateHardwarePressureEvidence(pressure HardwarePressureEvidence, baseline BaselineSetGraph, request ExpansionRequest) (string, error) {
	if pressure.SchemaVersion != HardwarePressureEvidenceSchemaVersion {
		return "", fmt.Errorf("unexpected schema %q", pressure.SchemaVersion)
	}
	if !validUpperSHA256(pressure.HardwareProfileSHA256) || !validUpperSHA256(pressure.EvidenceSHA256) {
		return "", fmt.Errorf("hardware profile/evidence identity is invalid")
	}
	if !pressure.EvidenceComplete || !pressure.InventoryReadOnly {
		return "", fmt.Errorf("hardware pressure evidence must be complete and read-only")
	}
	if pressure.RuntimeBenchmarkPerformed {
		return "", fmt.Errorf("runtime benchmark evidence is outside this execution-neutral subgate")
	}
	if !pressure.ProposalOnly || pressure.RealRuntimeQualificationClaimed || pressure.SyntheticCapacityQualificationClaimed {
		return "", fmt.Errorf("hardware pressure evidence opens an unauthorized qualification boundary")
	}
	switch pressure.CapacityBasis {
	case HardwarePressureBasisReadOnlyInventory, HardwarePressureBasisSynthetic:
	default:
		return "", fmt.Errorf("unsupported capacity_basis %q", pressure.CapacityBasis)
	}
	if err := validateProviderEvidence(pressure.ProviderTrustState, pressure.ObservedUnix, pressure.TTLSeconds, pressure.EvidenceSHA256, pressure.Reviewed, request.EvaluationUnix); err != nil {
		return "", err
	}
	if pressure.PhysicalMemoryBytes == 0 || pressure.DedicatedVRAMBytes == 0 || pressure.ShaderCacheStorageCapacityBytes == 0 {
		return "", fmt.Errorf("hardware capacity values must be positive")
	}
	if pressure.SceneResidencyBudgetBytes == 0 || pressure.ShaderCacheBudgetBytes == 0 || pressure.VisualProfileVRAMBudgetBytes == 0 {
		return "", fmt.Errorf("conservative pressure budgets must be positive")
	}
	if err := ensureWithinCapacity("scene residency", pressure.PhysicalMemoryBytes, pressure.ReservedSystemMemoryBytes, pressure.RequiredSystemMemoryHeadroomBytes, pressure.SceneResidencyBudgetBytes); err != nil {
		return "", err
	}
	if err := ensureWithinCapacity("visual VRAM", pressure.DedicatedVRAMBytes, pressure.ReservedVRAMBytes, pressure.RequiredVRAMHeadroomBytes, pressure.VisualProfileVRAMBudgetBytes); err != nil {
		return "", err
	}
	if err := ensureWithinCapacity("shader cache storage", pressure.ShaderCacheStorageCapacityBytes, pressure.ReservedShaderCacheStorageBytes, pressure.RequiredShaderCacheHeadroomBytes, pressure.ShaderCacheBudgetBytes); err != nil {
		return "", err
	}
	if baseline.SceneResidencyBytes > pressure.SceneResidencyBudgetBytes || baseline.ShaderCacheBytes > pressure.ShaderCacheBudgetBytes || baseline.VisualProfileVRAMBytes > pressure.VisualProfileVRAMBudgetBytes {
		return "", fmt.Errorf("pressure envelope does not preserve the frozen baseline")
	}
	if request.SceneResidencyBudgetBytes != 0 && request.SceneResidencyBudgetBytes > pressure.SceneResidencyBudgetBytes {
		return "", fmt.Errorf("requested scene-residency budget exceeds conservative hardware-pressure envelope")
	}
	if request.ShaderCacheBudgetBytes != 0 && request.ShaderCacheBudgetBytes > pressure.ShaderCacheBudgetBytes {
		return "", fmt.Errorf("requested shader-cache budget exceeds conservative hardware-pressure envelope")
	}
	if request.VisualProfileVRAMBudgetBytes != 0 && request.VisualProfileVRAMBudgetBytes > pressure.VisualProfileVRAMBudgetBytes {
		return "", fmt.Errorf("requested visual-profile VRAM budget exceeds conservative hardware-pressure envelope")
	}
	expected := hardwarePressureIdentity(pressure)
	if pressure.PressureSHA256 != expected {
		return "", fmt.Errorf("pressure_sha256 identity drift")
	}
	return expected, nil
}

func ensureWithinCapacity(label string, capacity uint64, reservations ...uint64) error {
	var total uint64
	for _, value := range reservations {
		if value > ^uint64(0)-total {
			return fmt.Errorf("%s capacity arithmetic overflow", label)
		}
		total += value
	}
	if total > capacity {
		return fmt.Errorf("%s pressure envelope exceeds capacity", label)
	}
	return nil
}

func validateDetailedResourceEvidenceSet(detailed []DetailedResourceEvidence, resources map[string]ResourceEvidence, evaluationUnix int64) (string, error) {
	if len(detailed) != len(resources) || len(detailed) == 0 || len(detailed) > maxEvidenceRecords {
		return "", fmt.Errorf("detailed resource evidence coverage mismatch: have %d records for %d candidates", len(detailed), len(resources))
	}
	byID := make(map[string]DetailedResourceEvidence, len(detailed))
	for index, raw := range detailed {
		item := raw
		item.CandidateID = strings.TrimSpace(item.CandidateID)
		aggregate, ok := resources[item.CandidateID]
		if !ok {
			return "", fmt.Errorf("detail %d references unknown candidate %q", index, item.CandidateID)
		}
		if _, exists := byID[item.CandidateID]; exists {
			return "", fmt.Errorf("duplicate detailed resource evidence for %q", item.CandidateID)
		}
		if item.SchemaVersion != DetailedResourceEvidenceSchemaVersion {
			return "", fmt.Errorf("candidate %q has unexpected detail schema %q", item.CandidateID, item.SchemaVersion)
		}
		if item.AggregateEvidenceSHA256 != aggregate.EvidenceSHA256 {
			return "", fmt.Errorf("candidate %q detailed evidence is not bound to aggregate evidence", item.CandidateID)
		}
		if !item.EvidenceComplete || item.UnknownComponentsPresent {
			return "", fmt.Errorf("candidate %q detailed resource evidence is incomplete or contains unknown components", item.CandidateID)
		}
		if item.RuntimeBenchmarkPerformed {
			return "", fmt.Errorf("candidate %q runtime benchmark evidence is outside this execution-neutral subgate", item.CandidateID)
		}
		switch item.EvidenceMethod {
		case ResourceEvidenceMethodStaticReview, ResourceEvidenceMethodToolObservation:
		default:
			return "", fmt.Errorf("candidate %q has unsupported evidence_method %q", item.CandidateID, item.EvidenceMethod)
		}
		if err := validateProviderEvidence(item.ProviderTrustState, item.ObservedUnix, item.TTLSeconds, item.ReviewEvidenceSHA256, item.Reviewed, evaluationUnix); err != nil {
			return "", fmt.Errorf("candidate %q detailed review evidence: %w", item.CandidateID, err)
		}
		scene, err := sceneResidencyBreakdownTotal(item.SceneResidency)
		if err != nil {
			return "", fmt.Errorf("candidate %q scene residency: %w", item.CandidateID, err)
		}
		shader, err := shaderCacheBreakdownTotal(item.ShaderCache)
		if err != nil {
			return "", fmt.Errorf("candidate %q shader cache: %w", item.CandidateID, err)
		}
		visual, err := visualVRAMBreakdownTotal(item.VisualVRAM)
		if err != nil {
			return "", fmt.Errorf("candidate %q visual VRAM: %w", item.CandidateID, err)
		}
		if scene != aggregate.SceneResidencyBytes || shader != aggregate.ShaderCacheBytes || visual != aggregate.VisualProfileVRAMBytes {
			return "", fmt.Errorf("candidate %q detailed resource totals do not match aggregate evidence", item.CandidateID)
		}
		expected := detailedResourceEvidenceIdentity(item)
		if item.DetailSHA256 != expected {
			return "", fmt.Errorf("candidate %q detail_sha256 identity drift", item.CandidateID)
		}
		byID[item.CandidateID] = item
	}
	ordered := make([]DetailedResourceEvidence, 0, len(byID))
	ids := make([]string, 0, len(byID))
	for id := range byID {
		ids = append(ids, id)
	}
	sort.Strings(ids)
	for _, id := range ids {
		ordered = append(ordered, byID[id])
	}
	return detailedResourceEvidenceSetIdentity(ordered), nil
}

func sceneResidencyBreakdownTotal(value SceneResidencyBreakdown) (uint64, error) {
	return checkedResourceSum(value.TextureBytes, value.MeshBytes, value.AnimationBytes, value.AudioBytes, value.ScriptAndDataBytes, value.GeneratedOutputBytes, value.OtherReviewedBytes)
}

func shaderCacheBreakdownTotal(value ShaderCacheBreakdown) (uint64, error) {
	return checkedResourceSum(value.PipelineCacheBytes, value.CompiledShaderBytes, value.OtherReviewedBytes)
}

func visualVRAMBreakdownTotal(value VisualVRAMBreakdown) (uint64, error) {
	return checkedResourceSum(value.TextureBytes, value.GeometryBytes, value.RenderTargetBytes, value.ShaderWorkingSetBytes, value.OtherReviewedBytes)
}

func checkedResourceSum(values ...uint64) (uint64, error) {
	var total uint64
	for _, value := range values {
		if value > ^uint64(0)-total {
			return 0, fmt.Errorf("resource component sum overflow")
		}
		total += value
	}
	return total, nil
}

func detailedResourceEvidenceIdentity(value DetailedResourceEvidence) string {
	value.DetailSHA256 = ""
	raw, _ := json.Marshal(value)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func detailedResourceEvidenceSetIdentity(values []DetailedResourceEvidence) string {
	copyValues := append([]DetailedResourceEvidence(nil), values...)
	sort.Slice(copyValues, func(i, j int) bool { return copyValues[i].CandidateID < copyValues[j].CandidateID })
	raw, _ := json.Marshal(copyValues)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func hardwarePressureIdentity(value HardwarePressureEvidence) string {
	value.PressureSHA256 = ""
	raw, _ := json.Marshal(value)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func pressureBoundExpansionPlanIdentity(value PressureBoundExpansionPlan) string {
	value.PlanSHA256 = ""
	raw, _ := json.Marshal(value)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
