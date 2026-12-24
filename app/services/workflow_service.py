ORDER_TRANSITIONS: dict[str, set[str]] = {
    "DRAFT": {"PENDING_FIRST_APPROVAL", "CANCELLED"},
    "PENDING_FIRST_APPROVAL": {"PENDING_PACKAGING_APPROVAL", "REJECTED", "CANCELLED"},
    "PENDING_PACKAGING_APPROVAL": {"READY_FOR_FULFILMENT", "REJECTED", "CANCELLED"},
    "READY_FOR_FULFILMENT": {"PACKING", "SHIPPED"},
    "PACKING": {"PACKED"},
    "PACKED": {"SHIPPED"},
    "SHIPPED": set(),
    "REJECTED": set(),
    "CANCELLED": set(),
}


class WorkflowService:
    FIRST_STAGE = "FIRST_APPROVAL"
    PACKAGING_STAGE = "PACKAGING_APPROVAL"
    STAGE_APPROVAL_STATUS = {
        FIRST_STAGE: "PENDING_PACKAGING_APPROVAL",
        PACKAGING_STAGE: "READY_FOR_FULFILMENT",
    }
    STAGE_PENDING_ORDER_STATUS = {
        FIRST_STAGE: "PENDING_FIRST_APPROVAL",
        PACKAGING_STAGE: "PENDING_PACKAGING_APPROVAL",
    }

    @staticmethod
    def can_transition(current_status: str, next_status: str) -> bool:
        return next_status in ORDER_TRANSITIONS.get(current_status, set())

    @classmethod
    def assert_transition(cls, current_status: str, next_status: str) -> None:
        if not cls.can_transition(current_status, next_status):
            raise ValueError(
                f"Invalid order status transition: {current_status} -> {next_status}."
            )
