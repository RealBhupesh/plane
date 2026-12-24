# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Auto-archive and auto-close must only look at a work item's live cycle and module links."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from plane.bgtasks.issue_automation_task import archive_old_issues, close_old_issues
from plane.db.models import Cycle, CycleIssue, Issue, Module, ModuleIssue, Project, State

pytestmark = pytest.mark.unit

ENDED = timedelta(days=-10)
RUNNING = timedelta(days=10)


@pytest.fixture(params=["archive", "close"])
def automation(request, db, workspace, create_user):
    """A stale work item, and a function that runs one automation and tells if it picked the item up."""
    project = Project.objects.create(
        name="Auto", identifier="AUTO", workspace=workspace, created_by=create_user, archive_in=1, close_in=1
    )
    backlog, completed, cancelled = (
        State.objects.create(name=group, group=group, project=project, workspace=workspace)
        for group in ["backlog", "completed", "cancelled"]
    )
    Project.objects.filter(pk=project.pk).update(default_state=cancelled)
    is_archive = request.param == "archive"
    issue = Issue.objects.create(
        name="Stale", project=project, workspace=workspace, state=completed if is_archive else backlog
    )
    # .update() skips auto_now, so the work item looks untouched for longer than the automation period
    Issue.objects.filter(pk=issue.pk).update(updated_at=timezone.now() - timedelta(days=60))

    def run():
        with patch("plane.bgtasks.issue_automation_task.issue_activity.delay") as delay:
            archive_old_issues() if is_archive else close_old_issues()
        issue.refresh_from_db()
        picked_up = issue.archived_at is not None if is_archive else issue.state_id == cancelled.id
        # One activity per work item, however many links it has
        assert delay.call_count == int(picked_up)
        return picked_up

    return issue, run


@pytest.fixture(params=["cycle", "module"])
def link(request, automation, create_user):
    """Link the work item to a new cycle or module ending ``ends_in`` from now (None: no end date)."""
    issue, _ = automation
    scope = {"project": issue.project, "workspace": issue.workspace}

    def make(ends_in, removed=False):
        end = None if ends_in is None else timezone.now() + ends_in
        if request.param == "cycle":
            cycle = Cycle.objects.create(name="C", owned_by=create_user, end_date=end, **scope)
            row = CycleIssue.objects.create(cycle=cycle, issue=issue, **scope)
        else:
            name = f"M{Module.objects.count()}"
            module = Module.objects.create(name=name, target_date=end and end.date(), **scope)
            row = ModuleIssue.objects.create(module=module, issue=issue, **scope)
        if removed:
            type(row).objects.filter(pk=row.pk).delete()

    return make


def test_removed_from_a_running_one_is_picked_up(automation, link):
    link(RUNNING, removed=True)
    assert automation[1]()


def test_moved_from_an_ended_to_a_running_one_is_left_alone(automation, link):
    link(ENDED, removed=True)
    link(RUNNING)
    assert not automation[1]()


@pytest.mark.parametrize("ends_in", [RUNNING, None])
def test_live_link_to_an_unfinished_one_blocks(automation, link, ends_in):
    link(ends_in)
    assert not automation[1]()


def test_live_link_to_an_ended_one_is_picked_up(automation, link):
    link(ENDED)
    assert automation[1]()


def test_no_links_is_picked_up(automation):
    assert automation[1]()


def test_several_ended_modules_log_one_activity(automation, create_user):
    issue, run = automation
    scope = {"project": issue.project, "workspace": issue.workspace}
    for name in ["A", "B"]:
        module = Module.objects.create(name=name, target_date=(timezone.now() + ENDED).date(), **scope)
        ModuleIssue.objects.create(module=module, issue=issue, **scope)
    assert run()
