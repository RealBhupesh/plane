# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Auto-close must only ever move a work item to a state of its own project."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from plane.bgtasks.issue_automation_task import close_old_issues
from plane.db.models import Issue, Project, State

pytestmark = pytest.mark.unit


@pytest.fixture
def make_project(db, workspace, create_user):
    def make(identifier, groups, **kwargs):
        project = Project.objects.create(
            name=identifier, identifier=identifier, workspace=workspace, created_by=create_user, **kwargs
        )
        states = {
            group: State.objects.create(name=group, group=group, project=project, workspace=workspace)
            for group in groups
        }
        return project, states

    return make


def _stale_issue(project, state):
    issue = Issue.objects.create(name="Stale", project=project, workspace=project.workspace, state=state)
    # .update() skips auto_now, so the work item looks untouched for longer than close_in
    Issue.objects.filter(pk=issue.pk).update(updated_at=timezone.now() - timedelta(days=60))
    return issue


@pytest.fixture
def other_project(make_project):
    """Created first, so an unscoped lookup finds its cancelled state."""
    return make_project("OTHER", ["cancelled"])


@patch("plane.bgtasks.issue_automation_task.issue_activity.delay")
def test_fallback_uses_the_projects_own_cancelled_state(_delay, other_project, make_project):
    project, states = make_project("OWN", ["backlog", "cancelled"], close_in=1)
    issue = _stale_issue(project, states["backlog"])

    close_old_issues()

    issue.refresh_from_db()
    assert issue.state_id == states["cancelled"].id


@patch("plane.bgtasks.issue_automation_task.issue_activity.delay")
def test_project_without_a_cancelled_state_is_skipped(delay, other_project, make_project):
    project, states = make_project("NONE", ["backlog"], close_in=1)
    issue = _stale_issue(project, states["backlog"])
    # Projects after the skipped one are still processed
    next_project, next_states = make_project("NEXT", ["backlog", "cancelled"], close_in=1)
    next_issue = _stale_issue(next_project, next_states["backlog"])

    close_old_issues()

    issue.refresh_from_db()
    next_issue.refresh_from_db()
    assert issue.state_id == states["backlog"].id
    assert next_issue.state_id == next_states["cancelled"].id
    assert [call.kwargs["issue_id"] for call in delay.call_args_list] == [next_issue.id]


@patch("plane.bgtasks.issue_automation_task.issue_activity.delay")
def test_configured_state_wins_over_the_fallback(_delay, make_project):
    project, states = make_project("CONF", ["backlog", "completed", "cancelled"], close_in=1)
    Project.objects.filter(pk=project.pk).update(default_state=states["completed"])
    issue = _stale_issue(project, states["backlog"])

    close_old_issues()

    issue.refresh_from_db()
    assert issue.state_id == states["completed"].id
