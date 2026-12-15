import io
import unittest
from datetime import date

from openpyxl import Workbook

import quality_summary


def make_xlsx(headers, rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet"
    ws.append(headers)
    for row in rows:
        ws.append(row)
    output = io.BytesIO()
    wb.save(output)
    wb.close()
    return output.getvalue()


def mapped_layout(region=True):
    headers = {
        "date": "日期",
        "ip": "IP 地址",
        "country": "国家/地区",
        "latency": "延迟",
        "speed": "平均速度",
    }
    layout = {
        "sheet": "Sheet",
        "header_row": 1,
        "start_row": 2,
        "date": "A",
        "ip": "B",
        "country": "C",
        "region": "D" if region else None,
        "latency": "E",
        "speed": "F",
        "headers": headers,
    }
    if region:
        layout["headers"]["region"] = "地区码"
    return layout


class QualitySummaryRegionAndFullPeriodTests(unittest.TestCase):
    def setUp(self):
        self.raw = make_xlsx(
            ["日期", "IP 地址", "国家/地区", "地区码", "延迟", "平均速度"],
            [
                [date(2026, 12, 1), "1.1.1.1", "美国", "LAX", "100 ms", "5 MB/s"],
                [date(2026, 12, 14), "1.1.1.1", "美国", "LAX", "80 ms", "8 MB/s"],
                [date(2026, 11, 30), "2.2.2.2", "美国", "SJC", "50 ms", "10 MB/s"],
                [None, "3.3.3.3", "美国", "LAX", "60 ms", "7 MB/s"],
                [date(2026, 12, 14), "4.4.4.4", "美国", "lax", "90 ms", "6 MB/s"],
            ],
        )

    def test_all_period_reads_entire_file_including_rows_without_dates(self):
        result = quality_summary.summarize(
            self.raw, "Sheet", None, today=date(2026, 12, 15),
            details=True, layout=mapped_layout(),
        )

        self.assertIsNone(result["days"])
        self.assertIsNone(result["from"])
        self.assertIsNone(result["to"])
        self.assertEqual(result["total"], 4)
        self.assertEqual(result["bad_dates"], 1)
        self.assertEqual(result["all_counts"], {"美国": 5})
        self.assertEqual(result["detail_rows"]["美国"][0]["region_code"], "LAX")

    def test_date_period_keeps_existing_window_filtering(self):
        result = quality_summary.summarize(
            self.raw, "Sheet", 7, today=date(2026, 12, 15),
            details=True, layout=mapped_layout(),
        )

        self.assertEqual(result["total"], 2)
        self.assertEqual(result["from"], "2026-12-09")
        self.assertEqual(result["to"], "2026-12-15")
        self.assertEqual(result["bad_dates"], 1)
        self.assertEqual(
            {row["region_code"] for row in result["detail_rows"]["美国"]},
            {"LAX"},
        )

    def test_country_detail_returns_region_code_counts_and_copyable_rows(self):
        snapshot = quality_summary.summarize(
            self.raw, "Sheet", None, today=date(2026, 12, 15),
            details=True, layout=mapped_layout(),
        )
        snapshot["updated"] = "2026-12-15T11:00:00+08:00"
        detail = quality_summary.country_detail(
            {"id": "source", "kind": "table"},
            {"snapshots": {"source": snapshot}},
            {"country": "美国"},
        )

        self.assertEqual(detail["region_counts"], [
            {"code": "LAX", "count": 3},
            {"code": "SJC", "count": 1},
        ])
        self.assertEqual(detail["unassigned_region_count"], 0)
        self.assertEqual(detail["delete_count"], 5)
        self.assertEqual(len(detail["rows"]), 4)

    def test_region_code_header_is_suggested_and_normalized(self):
        raw = make_xlsx(
            ["日期", "IP 地址", "国家/地区", "POP Code"],
            [[date(2026, 12, 14), "1.1.1.1", "美国", "lax"]],
        )
        sample = quality_summary.table_sample(raw, "Sheet")

        self.assertEqual(sample["suggested"]["region"], "D")
        self.assertEqual(sample["rows"][0]["clean"][3]["region"], "LAX")

    def test_ambiguous_region_headers_do_not_block_auto_detection(self):
        raw = make_xlsx(
            ["日期", "IP 地址", "国家/地区", "地区码", "POP Code"],
            [[date(2026, 12, 14), "1.1.1.1", "美国", "LAX", "LAX"]],
        )

        result = quality_summary.summarize(
            raw, "Sheet", None, today=date(2026, 12, 15), details=True,
        )

        self.assertIsNone(result["region_column"])
        result["updated"] = "2026-12-15T11:00:00+08:00"
        detail = quality_summary.country_detail(
            {"id": "source", "kind": "table"},
            {"snapshots": {"source": result}},
            {"country": "美国"},
        )
        self.assertEqual(detail["region_counts"], [])
        self.assertEqual(detail["unassigned_region_count"], 1)

    def test_region_code_column_is_optional_for_existing_table_layouts(self):
        raw = make_xlsx(
            ["日期", "IP 地址", "国家/地区", "延迟", "平均速度"],
            [[date(2026, 12, 14), "1.1.1.1", "美国", "80 ms", "8 MB/s"]],
        )
        layout = {
            "sheet": "Sheet",
            "header_row": 1,
            "start_row": 2,
            "date": "A",
            "ip": "B",
            "country": "C",
            "region": None,
            "latency": "D",
            "speed": "E",
            "headers": {
                "date": "日期",
                "ip": "IP 地址",
                "country": "国家/地区",
                "latency": "延迟",
                "speed": "平均速度",
            },
        }

        result = quality_summary.summarize(
            raw, "Sheet", None, today=date(2026, 12, 15),
            details=True, layout=layout,
        )
        result["updated"] = "2026-12-15T11:00:00+08:00"
        detail = quality_summary.country_detail(
            {"id": "source", "kind": "table"},
            {"snapshots": {"source": result}},
            {"country": "美国"},
        )

        self.assertIsNone(result["region_column"])
        self.assertEqual(detail["region_counts"], [])
        self.assertEqual(detail["unassigned_region_count"], 1)


if __name__ == "__main__":
    unittest.main()
