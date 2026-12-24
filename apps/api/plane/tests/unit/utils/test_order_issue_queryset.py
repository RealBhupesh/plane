# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""order_issue_queryset must give one order whether the caller paginates or not.

Views either iterate the returned queryset or hand the returned order_by to a paginator, which
orders the queryset again from it.
"""

import pytest

from plane.db.models import Issue, Project, State
from plane.utils.order_queryset import PRIORITY_ORDER, STATE_ORDER, order_issue_queryset
from plane.utils.paginator import OffsetPaginator

pytestmark = pytest.mark.unit


@pytest.fixture
def project(db, workspace, create_user):
    return Project.objects.create(name="Order", identifier="ORD", workspace=workspace, created_by=create_user)


def _both_orders(project, order_by, field):
    queryset, order_by_param = order_issue_queryset(Issue.objects.filter(project=project), order_by)
    paginated = OffsetPaginator(queryset=queryset, order_by=order_by_param).get_result(limit=100).results
    return list(queryset.values_list(field, flat=True)), [
        getattr(issue.state, "group") if field == "state__group" else getattr(issue, field) for issue in paginated
    ]


@pytest.mark.parametrize("order_by, expected", [("state__group", STATE_ORDER), ("-state__group", STATE_ORDER[::-1])])
def test_state_group_order(project, workspace, order_by, expected):
    # Created out of order, so the creation-date tiebreak cannot produce the expected order
    for group in ["started", "cancelled", "backlog", "completed", "unstarted"]:
        state = State.objects.create(name=group, group=group, project=project, workspace=workspace)
        Issue.objects.create(name=group, project=project, workspace=workspace, state=state)

    assert _both_orders(project, order_by, "state__group") == (expected, expected)


@pytest.mark.parametrize("order_by, expected", [("-priority", PRIORITY_ORDER), ("priority", PRIORITY_ORDER[::-1])])
def test_priority_order(project, workspace, order_by, expected):
    state = State.objects.create(name="Todo", group="backlog", project=project, workspace=workspace)
    for priority in ["medium", "none", "urgent", "low", "high"]:
        Issue.objects.create(name=priority, project=project, workspace=workspace, state=state, priority=priority)

    assert _both_orders(project, order_by, "priority") == (expected, expected)
