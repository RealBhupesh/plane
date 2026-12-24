# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Auto-archive and auto-close only look at an issue's live cycle and module links."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from plane.bgtasks.issue_automation_task import archive_old_issues, close_old_issues
from plane.db.models import Cycle, CycleIssue, Issue, Module, ModuleIssue, Project, State

pytestmark = pytest.mark.unit

PAST = timedelta(days=-10)
FUTURE = timedelta(days=10)


class Automation:
    """One automation (archive or close), a project it applies to, and an issue old enough for it."""

    def __init__(self, kind, workspace, user):
        self.kind = kind
        self.workspace = workspace
        self.user = user
        self.project = Project.objects.create(
            name="Automation",
            identifier="AUTO",
            workspace=workspace,
            created_by=user,
            archive_in=1 if kind == "archive" else 0,
            close_in=1 if kind == "close" else 0,
        )
        self.closed_state = self._state("Cancelled", "cancelled")
        self.project.default_state = self.closed_state
        self.project.save()
        self.initial_state = self._state("Done", "completed") if kind == "archive" else self._state("Todo", "backlog")
        self.issue = Issue.objects.create(
            name="Old", project=self.project, workspace=workspace, state=self.initial_state
        )
        # updated_at is auto_now, so it can only be backdated with update().
        Issue.objects.filter(pk=self.issue.pk).update(updated_at=timezone.now() - timedelta(days=60))

    def _state(self, name, group):
        return State.objects.create(name=name, project=self.project, workspace=self.workspace, group=group)

    def link(self, parent, ends_in, removed=False):
        """Link the issue to a new cycle/module ending `ends_in` from now (None: no end date)."""
        ends_at = None if ends_in is None else timezone.now() + ends_in
        common = {"project": self.project, "workspace": self.workspace}
        if parent == "cycle":
            cycle = Cycle.objects.create(name="C", owned_by=self.user, end_date=ends_at, **common)
            row = CycleIssue.objects.create(issue=self.issue, cycle=cycle, **common)
        else:
            module = Module.objects.create(
                name=f"M{Module.objects.count()}", target_date=ends_at and ends_at.date(), **common
            )
            row = ModuleIssue.objects.create(issue=self.issue, module=module, **common)
        if removed:
            type(row).objects.filter(pk=row.pk).delete()
            assert type(row).all_objects.get(pk=row.pk).deleted_at is not None

    def run(self):
        """Run the automation; return whether it acted on the issue."""
        with patch("plane.bgtasks.issue_automation_task.issue_activity.delay") as activity:
            archive_old_issues() if self.kind == "archive" else close_old_issues()
        self.issue.refresh_from_db()
        if self.kind == "archive":
            acted = self.issue.archived_at is not None
        else:
            acted = self.issue.state_id == self.closed_state.id
        # An acted-on issue is logged exactly once, however many links it has.
        assert activity.call_count == (1 if acted else 0)
        return acted


@pytest.fixture(params=["archive", "close"])
def automation(request, db, workspace, create_user):
    return Automation(request.param, workspace, create_user)


def test_unlinked_issue_is_processed(automation):
    assert automation.run()


@pytest.mark.parametrize("parent", ["cycle", "module"])
def test_removed_link_does_not_block(automation, parent):
    automation.link(parent, FUTURE, removed=True)
    assert automation.run()


@pytest.mark.parametrize("parent", ["cycle", "module"])
def test_live_link_to_running_parent_blocks(automation, parent):
    automation.link(parent, FUTURE)
    assert not automation.run()


@pytest.mark.parametrize("parent", ["cycle", "module"])
def test_live_link_to_ended_parent_does_not_block(automation, parent):
    automation.link(parent, PAST)
    assert automation.run()


@pytest.mark.parametrize("parent", ["cycle", "module"])
def test_live_link_to_parent_without_end_date_blocks(automation, parent):
    automation.link(parent, None)
    assert not automation.run()


@pytest.mark.parametrize("parent", ["cycle", "module"])
def test_removed_link_to_ended_parent_does_not_unblock(automation, parent):
    # Moved from an ended cycle/module to a running one: only the current link counts.
    automation.link(parent, PAST, removed=True)
    automation.link(parent, FUTURE)
    assert not automation.run()


@pytest.mark.parametrize("other_module", [FUTURE, None], ids=["running", "undated"])
def test_every_live_module_must_have_ended(automation, other_module):
    automation.link("module", PAST)
    automation.link("module", other_module)
    assert not automation.run()


def test_several_ended_modules_are_processed_once(automation):
    automation.link("module", PAST)
    automation.link("module", PAST)
    assert automation.run()
