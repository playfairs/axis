import json
import unittest
from datetime import UTC, datetime

from bot.extensions.lore.importer import (
    LoreBackupError,
    _filter_records_for_encoding,
    build_lore_import_plan,
    make_text_representable,
)


class LoreImportPlanTests(unittest.TestCase):
    def test_empty_backup_has_no_records(self) -> None:
        plan = build_lore_import_plan("")

        self.assertEqual(plan.records_detected, 0)
        self.assertEqual(plan.records, ())
        self.assertEqual(plan.failed_records, 0)

    def test_legacy_record_uses_defaults_for_new_fields(self) -> None:
        plan = build_lore_import_plan(
            """BEGIN;
            INSERT INTO "lore" ("id", "user_id", "content", "opted_out")
            VALUES (123, 456, 'legacy entry', FALSE);
            COMMIT;"""
        )

        self.assertEqual(plan.records_detected, 1)
        self.assertEqual(plan.failed_records, 0)
        self.assertGreater(plan.records_requiring_defaults, 0)
        self.assertEqual(plan.records[0][3:5], (456, "legacy entry"))

    def test_timestamps_reply_fields_and_unknown_metadata_are_preserved(self) -> None:
        plan = build_lore_import_plan(
            """INSERT INTO lore
            (id, user_id, content, timestamp, reply_to_id, reply_author_id,
             reply_content, import_tag)
            VALUES
            (123, 456, 'Lore; with ''quotes''', '2024-01-02T03:04:05+02:00',
             789, 987, 'replied text', 'archive');"""
        )

        row = plan.records[0]
        self.assertEqual(row[3:5], (456, "Lore; with 'quotes'"))
        self.assertEqual(row[6], datetime(2024, 1, 2, 1, 4, 5, tzinfo=UTC))
        self.assertEqual(row[9:12], (789, 987, "replied text"))
        self.assertEqual(json.loads(row[12]), {"import_tag": "archive"})

    def test_numeric_millisecond_timestamps_are_supported(self) -> None:
        plan = build_lore_import_plan(
            """INSERT INTO lore (id, user_id, content, timestamp)
            VALUES (123, 456, 'legacy entry', 1704164645000);"""
        )

        self.assertEqual(
            plan.records[0][6],
            datetime(2024, 1, 2, 3, 4, 5, tzinfo=UTC),
        )

    def test_records_without_ids_get_repeatable_distinct_synthetic_ids(self) -> None:
        source = """INSERT INTO lore (user_id, content)
            VALUES (456, 'legacy entry'), (456, 'legacy entry');"""

        first = build_lore_import_plan(source)
        second = build_lore_import_plan(source)

        first_ids = [record[2] for record in first.records]
        second_ids = [record[2] for record in second.records]
        self.assertEqual(first_ids, second_ids)
        self.assertTrue(all(identifier < 0 for identifier in first_ids))
        self.assertEqual(len(set(first_ids)), 2)

    def test_invalid_row_is_counted_without_discarding_compatible_rows(self) -> None:
        plan = build_lore_import_plan(
            """INSERT INTO lore (id, user_id, content)
            VALUES (123, 'not-an-id', 'invalid'), (124, 456, 'valid');"""
        )

        self.assertEqual(plan.records_detected, 2)
        self.assertEqual(plan.failed_records, 1)
        self.assertEqual(len(plan.records), 1)
        self.assertEqual(plan.records[0][3:5], (456, "valid"))

    def test_non_data_sql_is_rejected(self) -> None:
        with self.assertRaises(LoreBackupError):
            build_lore_import_plan("DROP TABLE lore;")

    def test_postgres_unrepresentable_text_is_counted_as_a_failed_row(self) -> None:
        plan = build_lore_import_plan(
            r"""INSERT INTO lore (id, user_id, content)
            VALUES (123, 456, E'bad\000text');"""
        )

        self.assertEqual(plan.records_detected, 1)
        self.assertEqual(plan.records, ())
        self.assertEqual(plan.failed_records, 1)

    def test_database_encoding_skips_only_untranslatable_records(self) -> None:
        plan = build_lore_import_plan(
            """INSERT INTO lore
            (id, user_id, content, reply_content, legacy_metadata)
            VALUES
            (123, 456, 'valid', NULL, NULL),
            (124, 457, 'emoji 😀', NULL, NULL),
            (125, 458, 'valid', 'reply 😀', NULL),
            (126, 459, 'valid', NULL, '{"tag": "😀"}'),
            (127, 460, 'café', NULL, NULL);"""
        )

        records, defaults, untranslatable = _filter_records_for_encoding(
            plan,
            "LATIN1",
        )

        self.assertEqual([record[2] for record in records], [123, 127])
        self.assertEqual(defaults, 2)
        self.assertEqual(untranslatable, 3)

        utf8_records, _, utf8_untranslatable = _filter_records_for_encoding(
            plan,
            "UTF8",
        )
        self.assertEqual(len(utf8_records), 5)
        self.assertEqual(utf8_untranslatable, 0)

    def test_text_is_replaced_only_when_unrepresentable_in_server_encoding(self) -> None:
        self.assertEqual(
            make_text_representable("café 😭", "LATIN1"),
            "café ?",
        )
        self.assertEqual(
            make_text_representable("café 😭", "UTF8"),
            "café 😭",
        )

    def test_incomplete_transaction_is_rejected(self) -> None:
        with self.assertRaises(LoreBackupError):
            build_lore_import_plan("BEGIN; INSERT INTO lore (id) VALUES (1);")


if __name__ == "__main__":
    unittest.main()
