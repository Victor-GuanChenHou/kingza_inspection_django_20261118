"""Item list with the "current" report of every item (the one with the latest
expiry date), plus counters used by the list page and the reminder e-mail."""
from collections import defaultdict

from django.db.models import Count, Min

from ..models import Item, Report, ReportFile
from ..serializers import item_dict, to_json_value


def _latest_first(report):
    """Sort key: has expiry first, latest expiry, latest test date, newest id."""
    exp, test = report.expiry_date, report.test_date
    return (
        exp is None,
        -(exp.toordinal() if exp else 0),
        test is None,
        -(test.toordinal() if test else 0),
        -report.id,
    )


def item_summaries(items=None):
    """Return one dict per item, in the shape of GET /api/items."""
    items = Item.objects.all() if items is None else items
    item_list = list(items)

    reports_by_item = defaultdict(list)
    for report in Report.objects.filter(item__in=items).order_by("id"):
        reports_by_item[report.item_id].append(report)

    file_stats = {
        row["report_id"]: row
        for row in ReportFile.objects.filter(report__item__in=items)
        .values("report_id")
        .annotate(n=Count("id"), first_id=Min("id"))
    }

    rows = []
    for item in item_list:
        reports = reports_by_item.get(item.id, [])
        latest = min(reports, key=_latest_first) if reports else None
        stats = [file_stats[r.id] for r in reports if r.id in file_stats]
        tags = [r.test_items for r in reports if r.test_items]

        row = item_dict(item)
        row.update(
            report_id=latest.id if latest else None,
            report_type=latest.report_type if latest else None,
            report_title=latest.title if latest else None,
            test_date=to_json_value(latest.test_date) if latest else None,
            expiry_date=to_json_value(latest.expiry_date) if latest else None,
            report_count=len(reports),
            file_count=sum(s["n"] for s in stats),
            report_file_count=file_stats[latest.id]["n"] if latest and latest.id in file_stats else 0,
            first_file_id=min((s["first_id"] for s in stats), default=None),
            test_items_all="、".join(tags) or None,
        )
        rows.append(row)
    return rows
