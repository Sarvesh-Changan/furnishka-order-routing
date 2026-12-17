"""Assignment history and lifecycle operations."""

from app.config import Settings
from app.domain.errors import AssignmentNotFoundError, InvalidStateTransitionError
from app.domain.models import Assignment, AssignmentStatus
from app.infra.db import connect, transaction
from app.infra.repositories import AssignmentRepository, DriverRepository
from app.services.routing_service import AssignmentView, RoutingService


class AssignmentService:
    """Read assignment history and perform idempotent state transitions."""

    def __init__(self, settings: Settings) -> None:
        """Store settings for short-lived connections."""

        self.settings = settings

    def list_assignments(self, status: AssignmentStatus | None = None) -> list[AssignmentView]:
        """Return assignment records newest first with current fleet information."""

        connection = connect(self.settings)
        try:
            repository = AssignmentRepository(connection)
            routing = RoutingService(self.settings)
            return [routing._assignment_view(connection, assignment)
                    for assignment in repository.list(status)]
        finally:
            connection.close()

    def get_assignment(self, order_id: str) -> AssignmentView:
        """Return the newest assignment record for an order ID."""

        connection = connect(self.settings)
        try:
            assignment = AssignmentRepository(connection).get_latest_by_order_id(order_id)
            if assignment is None:
                raise AssignmentNotFoundError(f"assignment for order_id {order_id} was not found")
            return RoutingService(self.settings)._assignment_view(connection, assignment)
        finally:
            connection.close()

    def cancel(self, order_id: str) -> AssignmentView:
        """Cancel an active assignment, freeing its driver and truck."""

        connection = connect(self.settings)
        try:
            with transaction(connection):
                repository = AssignmentRepository(connection)
                assignment = repository.get_latest_by_order_id(order_id)
                if assignment is None:
                    raise AssignmentNotFoundError(
                        f"assignment for order_id {order_id} was not found")
                if assignment.status == AssignmentStatus.CANCELLED:
                    return RoutingService(self.settings)._assignment_view(connection, assignment)
                if assignment.status == AssignmentStatus.COMPLETED:
                    raise InvalidStateTransitionError("completed assignments cannot be cancelled")
                updated = repository.set_status(assignment.id, AssignmentStatus.CANCELLED)
                return RoutingService(self.settings)._assignment_view(connection, updated)
        finally:
            connection.close()

    def complete(self, order_id: str) -> AssignmentView:
        """Complete an active assignment and add its hours exactly once."""

        connection = connect(self.settings)
        try:
            with transaction(connection):
                repository = AssignmentRepository(connection)
                assignment = repository.get_latest_by_order_id(order_id)
                if assignment is None:
                    raise AssignmentNotFoundError(
                        f"assignment for order_id {order_id} was not found")
                if assignment.status == AssignmentStatus.COMPLETED:
                    return RoutingService(self.settings)._assignment_view(connection, assignment)
                if assignment.status == AssignmentStatus.CANCELLED:
                    raise InvalidStateTransitionError("cancelled assignments cannot be completed")
                DriverRepository(connection).add_hours(assignment.driver_id, assignment.est_hours)
                updated = repository.set_status(assignment.id, AssignmentStatus.COMPLETED)
                return RoutingService(self.settings)._assignment_view(connection, updated)
        finally:
            connection.close()
