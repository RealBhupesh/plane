# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Work item updates whose activity was dropped or recorded with the wrong relation.

issue_activity logs and swallows exceptions, so an error while building one entry
loses every entry of that update.
"""

import json
from datetime import timedelta
from unittest import mock

import pytest
from django.utils import timezone

from plane.bgtasks.issue_activities_task import issue_activity
from plane.db.models import (
    Cycle,
    CycleIssue,
    Estimate,
    EstimatePoint,
    Issue,
    IssueActivity,
    Project,
    ProjectMember,
    State,
)
from plane.utils.cycle_transfer_issues import transfer_cycle_issues

pytestmark = pytest.mark.unit


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Home", identifier="HOME", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, workspace=workspace, role=20)
    return project


@pytest.fixture
def issue(project):
    state = State.objects.create(name="Todo", group="unstarted", project=project, workspace=project.workspace)
    return Issue.objects.create(name="Issue", project=project, workspace=project.workspace, state=state)


def _run(issue, user, type, requested_data, current_instance):
    issue_activity(
        type=type,
        requested_data=json.dumps(requested_data),
        current_instance=json.dumps(current_instance),
        issue_id=str(issue.id),
        actor_id=str(user.id),
        project_id=str(issue.project_id),
        epoch=int(timezone.now().timestamp()),
    )


@pytest.mark.parametrize("estimate_type", ["points", "categories"])
def test_clearing_the_estimate_is_recorded_with_the_rest_of_the_update(issue, create_user, estimate_type):
    scope = {"project": issue.project, "workspace": issue.workspace}
    estimate = Estimate.objects.create(name="Estimate", type=estimate_type, **scope)
    point = EstimatePoint.objects.create(estimate=estimate, value="3", **scope)

    _run(
        issue,
        create_user,
        "issue.activity.updated",
        {"estimate_point": None, "priority": "high"},
        {"estimate_point": str(point.id), "priority": "low"},
    )

    activity = IssueActivity.objects.get(issue=issue, field=f"estimate_{estimate_type}")
    assert (activity.verb, activity.old_value, activity.new_value) == ("removed", "3", None)
    assert activity.old_identifier == point.id
    assert IssueActivity.objects.filter(issue=issue, field="priority", new_value="high").exists()


def test_clearing_an_estimate_point_that_no_longer_exists_is_recorded(issue, create_user):
    missing = "00000000-0000-4000-8000-000000000000"
    _run(issue, create_user, "issue.activity.updated", {"estimate_point": None}, {"estimate_point": missing})

    # The type is unknown, so the generic field name, which the web app also renders, is used
    assert IssueActivity.objects.get(issue=issue, field="estimate_point").verb == "removed"


def test_transferring_cycle_issues_is_recorded(issue, create_user):
    scope = {"project": issue.project, "workspace": issue.workspace, "owned_by": create_user}
    now = timezone.now()
    old = Cycle.objects.create(
        name="Old", start_date=now - timedelta(days=9), end_date=now - timedelta(days=2), **scope
    )
    new = Cycle.objects.create(name="New", start_date=now, end_date=now + timedelta(days=7), **scope)
    CycleIssue.objects.create(cycle=old, issue=issue, project=issue.project, workspace=issue.workspace)

    with (
        mock.patch("plane.utils.cycle_transfer_issues.issue_activity") as task,
        mock.patch("plane.utils.cycle_transfer_issues.base_host", return_value="http://testserver"),
    ):
        result = transfer_cycle_issues(
            slug=issue.workspace.slug,
            project_id=issue.project_id,
            cycle_id=old.id,
            new_cycle_id=new.id,
            request=mock.Mock(),
            user_id=create_user.id,
        )
    assert result == {"success": True}
    issue_activity(**{**task.delay.call_args.kwargs, "notification": False, "origin": None})

    activity = IssueActivity.objects.get(issue=issue, field="cycles")
    assert (activity.verb, activity.old_value, activity.new_value) == ("updated", "Old", "New")


@pytest.mark.parametrize(
    "relation_type,inverse",
    [
        ("blocked_by", "blocking"),
        ("blocking", "blocked_by"),
        ("start_before", "start_after"),
        ("start_after", "start_before"),
        ("finish_before", "finish_after"),
        ("finish_after", "finish_before"),
        ("implements", "implemented_by"),
        ("implemented_by", "implements"),
        ("relates_to", "relates_to"),
        ("duplicate", "duplicate"),
    ],
)
def test_removing_a_relation_records_the_inverse_on_the_other_issue(issue, create_user, relation_type, inverse):
    other = Issue.objects.create(name="Other", project=issue.project, workspace=issue.workspace, state=issue.state)

    _run(
        issue,
        create_user,
        "issue_relation.activity.deleted",
        {"relation_type": relation_type, "related_issue": str(other.id)},
        {},
    )

    own = IssueActivity.objects.get(issue=issue, verb="deleted")
    assert (own.field, own.old_identifier) == (relation_type, other.id)
    others = IssueActivity.objects.get(issue=other, verb="deleted")
    assert (others.field, others.old_identifier) == (inverse, issue.id)
    assert others.comment == f"deleted {inverse} relation"
