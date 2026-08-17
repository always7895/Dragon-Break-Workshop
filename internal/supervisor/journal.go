package supervisor

import (
	"encoding/json"
	"fmt"
	"time"

	"skyrimmodops/supervisor/internal/hashx"
)

type Journal struct {
	Events []JournalEvent
}

func (j *Journal) Add(phase, event, detail string) error {
	prev := ""
	if len(j.Events) > 0 {
		prev = j.Events[len(j.Events)-1].Hash
	}
	entry := JournalEvent{
		Index: len(j.Events) + 1, Time: time.Now().UTC(), Phase: phase,
		Event: event, Detail: detail, PreviousHash: prev,
	}
	payload := struct {
		Index        int       `json:"index"`
		Time         time.Time `json:"time"`
		Phase        string    `json:"phase"`
		Event        string    `json:"event"`
		Detail       string    `json:"detail,omitempty"`
		PreviousHash string    `json:"previous_hash"`
	}{entry.Index, entry.Time, entry.Phase, entry.Event, entry.Detail, entry.PreviousHash}
	data, err := json.Marshal(payload)
	if err != nil {
		return err
	}
	entry.Hash = hashx.Bytes(data)
	j.Events = append(j.Events, entry)
	return nil
}

func (j Journal) Bytes() ([]byte, error) {
	out := []byte{}
	for _, event := range j.Events {
		data, err := json.Marshal(event)
		if err != nil {
			return nil, err
		}
		out = append(out, data...)
		out = append(out, '\n')
	}
	return out, nil
}

func (j Journal) FinalHash() string {
	if len(j.Events) == 0 {
		return ""
	}
	return j.Events[len(j.Events)-1].Hash
}

func (j Journal) Verify() error {
	prev := ""
	for i, event := range j.Events {
		if event.Index != i+1 || event.PreviousHash != prev {
			return fmt.Errorf("journal chain mismatch at event %d", i+1)
		}
		payload := struct {
			Index        int       `json:"index"`
			Time         time.Time `json:"time"`
			Phase        string    `json:"phase"`
			Event        string    `json:"event"`
			Detail       string    `json:"detail,omitempty"`
			PreviousHash string    `json:"previous_hash"`
		}{event.Index, event.Time, event.Phase, event.Event, event.Detail, event.PreviousHash}
		data, err := json.Marshal(payload)
		if err != nil {
			return err
		}
		if hashx.Bytes(data) != event.Hash {
			return fmt.Errorf("journal event hash mismatch at %d", i+1)
		}
		prev = event.Hash
	}
	return nil
}
