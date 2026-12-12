"""Messages, action vocabulary and token grammar of the Phase 1 decode loop."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

GRAMMAR_VERSION = "botranch.phase1.action-grammar.v1"
MODEL_VERSION = "reference-policy-v1"

# ---------------------------------------------------------------- vocabulary
ACTIONS = ("MOVE_TO_PICK", "CLOSE_GRIPPER", "LIFT", "MOVE_TO_PLACE", "OPEN_GRIPPER", "WAIT", "END_TASK")
DEVICES = ("ARM0",)
TARGETS = ("PICK", "PLACE", "NONE")
REASONS = ("DONE", "WORKPIECE_MISSING", "AMR_ABSENT", "GRIP_RETRY_EXHAUSTED", "PLACE_OCCUPIED")

VOCAB: Tuple[str, ...] = (
    ("BOS", "EOS", "SEP")
    + tuple("ACT_" + a for a in ACTIONS)
    + tuple("DEV_" + d for d in DEVICES)
    + tuple("TGT_" + t for t in TARGETS)
    + tuple("RSN_" + r for r in REASONS)
)
TOKEN_ID: Dict[str, int] = {name: i for i, name in enumerate(VOCAB)}
BOS, EOS, SEP = TOKEN_ID["BOS"], TOKEN_ID["EOS"], TOKEN_ID["SEP"]

# The only target each action may take.
ACTION_TARGET = {
    "MOVE_TO_PICK": "PICK",
    "MOVE_TO_PLACE": "PLACE",
    "CLOSE_GRIPPER": "NONE",
    "LIFT": "NONE",
    "OPEN_GRIPPER": "NONE",
    "WAIT": "NONE",
}


class Grammar:
    """Finite-state action grammar used to mask logits.

    sequence := action* ( EOS | end_task )
    action   := ACT_x DEV_d TGT_t SEP          (TGT_t fixed by ACT_x)
    end_task := ACT_END_TASK RSN_r SEP EOS
    """

    def __init__(self) -> None:
        self.state = "ACT"
        self.action: Optional[str] = None

    def allowed(self) -> List[int]:
        if self.state == "ACT":
            return [TOKEN_ID["ACT_" + a] for a in ACTIONS] + [EOS]
        if self.state == "DEV":
            return [TOKEN_ID["DEV_" + d] for d in DEVICES]
        if self.state == "TGT":
            return [TOKEN_ID["TGT_" + ACTION_TARGET[self.action]]]
        if self.state == "RSN":
            return [TOKEN_ID["RSN_" + r] for r in REASONS]
        if self.state == "SEP":
            return [SEP]
        if self.state == "EOS":
            return [EOS]
        return []

    def advance(self, token: int) -> None:
        if token not in self.allowed():
            raise ValueError(f"token {VOCAB[token]} not allowed in grammar state {self.state}")
        name = VOCAB[token]
        if self.state == "ACT":
            if token == EOS:
                self.state = "END"
            else:
                self.action = name[4:]
                self.state = "RSN" if self.action == "END_TASK" else "DEV"
        elif self.state == "DEV":
            self.state = "TGT"
        elif self.state in ("TGT", "RSN"):
            self._after_sep = "EOS" if self.action == "END_TASK" else "ACT"
            self.state = "SEP"
        elif self.state == "SEP":
            self.state = self._after_sep
        elif self.state == "EOS":
            self.state = "END"


# ------------------------------------------------------------------ messages
@dataclass(frozen=True)
class Snapshot:
    """Versioned facts the coordinator read from the scene before submitting."""

    version: int
    amr_present: bool
    workpiece: str          # 'amr' | 'gripper' | 'place' | 'missing'
    gripper_closed: bool
    arm: str                # 'home' | 'pick' | 'lifted' | 'place'
    place_free: bool
    grip_failures: int = 0


@dataclass(frozen=True)
class DecodeRequest:
    task_id: str
    plan_epoch: int
    snapshot: Snapshot
    max_new_tokens: int = 64
    model_version: str = MODEL_VERSION
    grammar_version: str = GRAMMAR_VERSION
    revocation_reason: str = ""    # why the previous plan of this task was revoked, if any


@dataclass(frozen=True)
class ActionCandidate:
    action_id: str
    task_id: str
    plan_epoch: int
    action: str
    device: str = "ARM0"
    target: str = "NONE"
    reason: str = ""        # only for END_TASK


@dataclass(frozen=True)
class ExecutionFeedback:
    action_id: str
    task_id: str
    plan_epoch: int
    status: str             # 'completed' | 'failed' | 'timeout' | 'rejected' | 'restarted'
    code: str = ""
    fact_updates: Dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class PlanRevocation:
    task_id: str
    invalidated_epoch: int
    reason: str
    snapshot_version: int


def preconditions_ok(action: str, facts: Snapshot) -> Tuple[bool, str]:
    """Facts an action depends on. Checked by the gate before dispatch and again by the controller."""
    holding = facts.workpiece == "gripper"
    if action == "MOVE_TO_PICK":
        if not facts.amr_present:
            return False, "AMR_ABSENT"
        if facts.workpiece != "amr":
            return False, "WORKPIECE_NOT_ON_AMR"
        if facts.gripper_closed:
            return False, "GRIPPER_NOT_OPEN"
    elif action == "CLOSE_GRIPPER":
        if not facts.amr_present:
            return False, "AMR_ABSENT"
        if facts.workpiece != "amr":
            return False, "WORKPIECE_NOT_ON_AMR"
        if facts.arm != "pick":
            return False, "ARM_NOT_AT_PICK"
        if facts.gripper_closed:
            return False, "GRIPPER_NOT_OPEN"
    elif action == "LIFT":
        if not holding:
            return False, "GRIP_NOT_CONFIRMED"
        if facts.arm != "pick":
            return False, "ARM_NOT_AT_PICK"
    elif action == "MOVE_TO_PLACE":
        if not holding:
            return False, "GRIP_NOT_CONFIRMED"
        if facts.arm != "lifted":
            return False, "ARM_NOT_LIFTED"
        if not facts.place_free:
            return False, "PLACE_OCCUPIED"
    elif action == "OPEN_GRIPPER":
        if not facts.gripper_closed:
            return False, "GRIPPER_ALREADY_OPEN"
        if holding and facts.arm != "place":
            return False, "WOULD_DROP_WORKPIECE"
    elif action not in ("WAIT", "END_TASK"):
        return False, "UNKNOWN_ACTION"
    return True, ""
