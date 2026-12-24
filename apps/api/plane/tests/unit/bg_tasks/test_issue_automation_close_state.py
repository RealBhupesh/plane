# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Without a default state, auto-close uses the project's own cancelled state, or skips the project."""

import json
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from plane.bgtasks.issue_automation_task import close_old_issues
from plane.db.models import Issue, Project, State

pytestmark = pytest.mark.unit


@pytest.fixture
def make_project(db, workspace, create_user):
    def make(identifier, groups, close_in=1):
        """Create a project without a default state, and one state per group in ascending sequence."""
        project = Project.objects.create(
            name=identifier, identifier=identifier, workspace=workspace, created_by=create_user, close_in=close_in
        )
        states = {
            group: State.objects.create(name=group, project=project, workspace=workspace, group=group)
            for group in groups
        }
        return project, states

    return make


def _old_issue(project, state):
    issue = Issue.objects.create(name="Old", project=project, workspace=project.workspace, state=state)
    # updated_at is auto_now, so it can only be backdated with update().
    Issue.objects.filter(pk=issue.pk).update(updated_at=timezone.now() - timedelta(days=60))
    return issue


@pytest.fixture
def run_close():
    """Run the automation; return {issue id: state id it was logged as closed to}."""

    def run():
        with patch("plane.bgtasks.issue_automation_task.issue_activity.delay") as activity:
            close_old_issues()
        return {
            call.kwargs["issue_id"]: json.loads(call.kwargs["requested_data"])["closed_to"]
            for call in activity.call_args_list
        }

    return run


def test_closes_to_own_cancelled_state(make_project, run_close):
    _, other_states = make_project("OTHER", ["cancelled"], close_in=0)
    project, states = make_project("OWN", ["backlog", "cancelled"])
    issue = _old_issue(project, states["backlog"])
    # Precondition: an unscoped lookup picks the other project's state.
    assert State.objects.filter(group="cancelled").first() == other_states["cancelled"]

    logged = run_close()

    issue.refresh_from_db()
    assert issue.state_id == states["cancelled"].id
    assert logged == {issue.id: str(states["cancelled"].id)}


def test_project_without_cancelled_state_is_skipped(make_project, run_close):
    # One closable project on each side of the skipped one, so whatever order projects
    # are processed in, one of them comes after the skip.
    before, before_states = make_project("BEFORE", ["backlog", "cancelled"])
    skipped, skipped_states = make_project("SKIPPED", ["backlog"])
    after, after_states = make_project("AFTER", ["backlog", "cancelled"])
    before_issue = _old_issue(before, before_states["backlog"])
    skipped_issue = _old_issue(skipped, skipped_states["backlog"])
    after_issue = _old_issue(after, after_states["backlog"])

    logged = run_close()

    skipped_issue.refresh_from_db()
    assert skipped_issue.state_id == skipped_states["backlog"].id
    assert logged == {
        before_issue.id: str(before_states["cancelled"].id),
        after_issue.id: str(after_states["cancelled"].id),
    }


def test_no_cancelled_state_anywhere_leaves_issue_untouched(make_project, run_close):
    project, states = make_project("OWN", ["backlog"])
    issue = _old_issue(project, states["backlog"])

    logged = run_close()

    issue.refresh_from_db()
    assert issue.state_id == states["backlog"].id
    assert logged == {}
