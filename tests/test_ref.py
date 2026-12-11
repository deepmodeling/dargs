"""Tests for $ref loading from external JSON/YAML files."""

from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from typing import Dict

from dargs import Argument
from dargs.check import check
from dargs.dargs import ArgumentTypeError, ArgumentValueError


class TestRef(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.mkdtemp()

    def tearDown(self) -> None:
        import shutil

        shutil.rmtree(self._tmpdir, ignore_errors=True)

    def _tmpfile(self, name: str) -> str:
        return os.path.join(self._tmpdir, name)

    def _write_json(self, name: str, data: dict) -> str:
        path = self._tmpfile(name)
        with open(path, "w") as f:
            json.dump(data, f)
        return path

    def _write_yaml(self, name: str, text: str) -> str:
        path = self._tmpfile(name)
        with open(path, "w") as f:
            f.write(text)
        return path

    def test_ref_not_allowed_by_default(self) -> None:
        """$ref raises ValueError when allow_ref is not set (secure by default)."""
        ref_path = self._write_json("ref_default.json", {"sub1": 1})
        ca = Argument("base", dict, [Argument("sub1", int)])
        with self.assertRaises(ValueError):
            ca.check({"base": {"$ref": ref_path}})
        with self.assertRaises(ValueError):
            ca.normalize({"base": {"$ref": ref_path}})
        with self.assertRaises(ValueError):
            ca.check_value({"$ref": ref_path})
        with self.assertRaises(ValueError):
            ca.normalize_value({"$ref": ref_path})

    def test_ref_json_check(self) -> None:
        """$ref to a JSON file is resolved before check."""
        ref_path = self._write_json("ref_test.json", {"sub1": 1, "sub2": "hello"})
        ca = Argument(
            "base",
            dict,
            [
                Argument("sub1", int),
                Argument("sub2", str),
            ],
        )
        ca.check({"base": {"$ref": ref_path}}, allow_ref=True)

    def test_ref_json_normalize(self) -> None:
        """$ref to a JSON file is resolved before normalize."""
        ref_path = self._write_json("ref_norm.json", {"sub1": 1})
        ca = Argument(
            "base",
            dict,
            [
                Argument("sub1", int),
                Argument("sub2", str, optional=True, default="default"),
            ],
        )
        result = ca.normalize({"base": {"$ref": ref_path}}, allow_ref=True)
        self.assertEqual(result["base"]["sub1"], 1)
        self.assertEqual(result["base"]["sub2"], "default")

    def test_ref_local_override(self) -> None:
        """Keys in the dict alongside $ref override keys from the loaded file."""
        ref_path = self._write_json(
            "ref_override.json", {"sub1": 1, "sub2": "from_file"}
        )
        ca = Argument(
            "base",
            dict,
            [
                Argument("sub1", int),
                Argument("sub2", str),
            ],
        )
        result = ca.normalize(
            {"base": {"$ref": ref_path, "sub2": "local"}}, allow_ref=True
        )
        self.assertEqual(result["base"]["sub1"], 1)
        self.assertEqual(result["base"]["sub2"], "local")

    def test_ref_repeated_reference_in_local_override(self) -> None:
        """A local nested ref may independently reuse its parent's target."""
        shared_path = self._write_json("ref_repeated.json", {"value": 1})
        ca = Argument(
            "base",
            dict,
            [
                Argument("value", int),
                Argument("nested", dict, [Argument("value", int)]),
            ],
        )

        ca.check(
            {
                "base": {
                    "$ref": shared_path,
                    "nested": {"$ref": shared_path},
                }
            },
            allow_ref=True,
        )

    def test_ref_yaml(self) -> None:
        """$ref to a YAML file is resolved when pyyaml is installed."""
        if importlib.util.find_spec("yaml") is None:
            self.skipTest("pyyaml not installed")
        ref_path = self._write_yaml("ref_test.yaml", "sub1: 42\nsub2: yaml_val\n")
        ca = Argument(
            "base",
            dict,
            [
                Argument("sub1", int),
                Argument("sub2", str),
            ],
        )
        ca.check({"base": {"$ref": ref_path}}, allow_ref=True)

    def test_ref_yml_extension(self) -> None:
        """$ref works with .yml extension as well."""
        if importlib.util.find_spec("yaml") is None:
            self.skipTest("pyyaml not installed")
        ref_path = self._write_yaml("ref_test.yml", "sub1: 7\nsub2: yml_val\n")
        ca = Argument(
            "base",
            dict,
            [
                Argument("sub1", int),
                Argument("sub2", str),
            ],
        )
        ca.check({"base": {"$ref": ref_path}}, allow_ref=True)

    def test_ref_unsupported_extension(self) -> None:
        """$ref with unsupported extension raises ValueError."""
        ref_path = self._tmpfile("ref_test.toml")
        with open(ref_path, "w") as f:
            f.write("sub1 = 1\n")
        ca = Argument("base", dict, [Argument("sub1", int)])
        with self.assertRaises(ValueError):
            ca.check({"base": {"$ref": ref_path}}, allow_ref=True)

    def test_ref_check_value(self) -> None:
        """$ref is resolved when using check_value."""
        ref_path = self._write_json("ref_val.json", {"sub1": 5, "sub2": "v"})
        ca = Argument(
            "base",
            dict,
            [
                Argument("sub1", int),
                Argument("sub2", str),
            ],
        )
        ca.check_value({"$ref": ref_path}, allow_ref=True)

    def test_ref_check_value_nested_relative_ref_uses_containing_file(self) -> None:
        """Nested refs from a root ref resolve beside the declaring file."""
        source_dir = os.path.join(self._tmpdir, "source")
        cwd_dir = os.path.join(self._tmpdir, "cwd")
        os.mkdir(source_dir)
        os.mkdir(cwd_dir)

        inner_path = os.path.join(source_dir, "inner.json")
        outer_path = os.path.join(source_dir, "outer.json")
        with open(inner_path, "w") as f:
            json.dump({"value": 11}, f)
        with open(outer_path, "w") as f:
            json.dump({"nested": {"$ref": "inner.json"}}, f)

        # A different file in the working directory makes accidental CWD-based
        # resolution fail type validation instead of hiding the regression.
        with open(os.path.join(cwd_dir, "inner.json"), "w") as f:
            json.dump({"value": "wrong"}, f)

        ca = Argument(
            "base",
            dict,
            [Argument("nested", dict, [Argument("value", int)])],
        )
        original_cwd = os.getcwd()
        try:
            os.chdir(cwd_dir)
            ca.check_value({"$ref": outer_path}, allow_ref=True)
        finally:
            os.chdir(original_cwd)

    def test_ref_check_value_root_extra_check(self) -> None:
        """Root extra checks run against the contents loaded from ``$ref``."""
        ref_path = self._write_json("ref_root_extra.json", {"sub1": 5})
        ca = Argument(
            "base",
            dict,
            [Argument("sub1", int)],
            extra_check=lambda value: value["sub1"] == 5,
        )
        ca.check_value({"$ref": ref_path}, allow_ref=True)

    def test_ref_normalize_value(self) -> None:
        """$ref is resolved when using normalize_value."""
        ref_path = self._write_json("ref_normval.json", {"sub1": 99})
        ca = Argument(
            "base",
            dict,
            [
                Argument("sub1", int),
                Argument("sub2", str, optional=True, default="d"),
            ],
        )
        result = ca.normalize_value({"$ref": ref_path}, allow_ref=True)
        self.assertEqual(result["sub1"], 99)
        self.assertEqual(result["sub2"], "d")

    def test_ref_check_no_mutation(self) -> None:
        """check() with allow_ref=True does not mutate the caller's data."""
        ref_path = self._write_json("ref_nomut.json", {"sub1": 1, "sub2": "v"})
        ca = Argument(
            "base",
            dict,
            [
                Argument("sub1", int),
                Argument("sub2", str),
            ],
        )
        original = {"base": {"$ref": ref_path}}
        ca.check(original, allow_ref=True)
        # $ref key must still be present in the original
        self.assertIn("$ref", original["base"])

    def test_ref_check_value_no_mutation(self) -> None:
        """check_value() with allow_ref=True does not mutate the caller's data."""
        ref_path = self._write_json("ref_nomut_val.json", {"sub1": 1, "sub2": "v"})
        ca = Argument(
            "base",
            dict,
            [
                Argument("sub1", int),
                Argument("sub2", str),
            ],
        )
        original = {"$ref": ref_path}
        ca.check_value(original, allow_ref=True)
        self.assertIn("$ref", original)

    def test_ref_non_dict_content(self) -> None:
        """$ref pointing to a non-dict file raises ValueError."""
        ref_path = self._write_json("ref_list.json", [1, 2, 3])
        ca = Argument("base", dict, [Argument("sub1", int)])
        with self.assertRaises(ValueError):
            ca.check({"base": {"$ref": ref_path}}, allow_ref=True)

    def test_ref_cyclic_detection(self) -> None:
        """Cyclic $ref raises ValueError."""
        # Write a file that points back to itself
        ref_path = self._tmpfile("ref_cyclic.json")
        with open(ref_path, "w") as f:
            json.dump({"$ref": ref_path}, f)
        ca = Argument("base", dict, [Argument("sub1", int, optional=True)])
        with self.assertRaises(ValueError, msg="Cyclic $ref"):
            ca.check({"base": {"$ref": ref_path}}, allow_ref=True)

    def test_ref_nested_cycle_detection(self) -> None:
        """Cycles crossing nested mappings are detected by the traversal context."""
        first_path = self._write_json(
            "ref_nested_cycle_first.json",
            {"nested": {"$ref": "ref_nested_cycle_second.json"}},
        )
        self._write_json(
            "ref_nested_cycle_second.json",
            {"nested": {"$ref": "ref_nested_cycle_first.json"}},
        )
        ca = Argument(
            "base",
            dict,
            [
                Argument(
                    "nested",
                    dict,
                    [
                        Argument(
                            "nested",
                            dict,
                            [Argument("nested", dict)],
                        )
                    ],
                )
            ],
        )

        with self.assertRaisesRegex(ValueError, "Cyclic \\$ref detected"):
            ca.check({"base": {"$ref": first_path}}, allow_ref=True)

    def test_ref_chained(self) -> None:
        """A nested relative $ref resolves beside the file that declares it."""
        self._write_json("ref_inner.json", {"sub1": 7, "sub2": "inner"})
        outer_path = self._write_json(
            "ref_outer.json",
            {"$ref": "ref_inner.json"},
        )
        ca = Argument(
            "base",
            dict,
            [
                Argument("sub1", int),
                Argument("sub2", str),
            ],
        )
        result = ca.normalize({"base": {"$ref": outer_path}}, allow_ref=True)
        self.assertEqual(result["base"]["sub1"], 7)
        self.assertEqual(result["base"]["sub2"], "inner")

    def test_ref_nested_mapping(self) -> None:
        """A relative $ref in a nested mapping uses its containing file."""
        self._write_json("ref_nested_inner.json", {"value": 11})
        outer_path = self._write_json(
            "ref_nested_outer.json",
            {"nested": {"$ref": "ref_nested_inner.json"}},
        )
        ca = Argument(
            "base",
            dict,
            [Argument("nested", dict, [Argument("value", int)])],
        )

        result = ca.normalize({"base": {"$ref": outer_path}}, allow_ref=True)

        self.assertEqual(result["base"]["nested"]["value"], 11)

    def test_ref_check_extra_check_and_nested_extra_check(self) -> None:
        """check() and nested subfields run extra_check on resolved $ref data."""
        ref_path = self._write_json("ref_extra_ok.json", {"sub1": 5})
        bad_path = self._write_json("ref_extra_bad.json", {"sub1": 0})
        child = Argument(
            "base",
            dict,
            [Argument("sub1", int)],
            extra_check=lambda value: value["sub1"] == 5,
        )
        parent = Argument("root", dict, [child])

        child.check({"base": {"$ref": ref_path}}, allow_ref=True)
        parent.check({"root": {"base": {"$ref": ref_path}}}, allow_ref=True)
        parent.check_value({"base": {"$ref": ref_path}}, allow_ref=True)

        with self.assertRaises(ArgumentValueError):
            child.check({"base": {"$ref": bad_path}}, allow_ref=True)
        with self.assertRaises(ArgumentValueError):
            parent.check_value({"base": {"$ref": bad_path}}, allow_ref=True)

    def test_ref_typed_dict_check(self) -> None:
        """Typed mapping annotations validate the resolved $ref mapping."""
        good_path = self._write_json("ref_typed_ok.json", {"a": 1, "b": 2})
        bad_path = self._write_json("ref_typed_bad.json", {"a": "not_int"})
        ca = Argument("weights", Dict[str, int])

        ca.check({"weights": {"$ref": good_path}}, allow_ref=True)
        with self.assertRaises(ArgumentTypeError):
            ca.check({"weights": {"$ref": bad_path}}, allow_ref=True)

    def test_ref_nested_dir_chain_with_extra_check(self) -> None:
        """Nested refs across directories keep their own base dir after pre-resolution."""
        dir_a = os.path.join(self._tmpdir, "dir_a")
        dir_b = os.path.join(self._tmpdir, "dir_b")
        cwd_dir = os.path.join(self._tmpdir, "cwd_chain")
        os.mkdir(dir_a)
        os.mkdir(dir_b)
        os.mkdir(cwd_dir)

        with open(os.path.join(dir_b, "leaf.json"), "w") as f:
            json.dump({"val": 42}, f)
        with open(os.path.join(dir_a, "leaf.json"), "w") as f:
            json.dump({"val": "wrong_a"}, f)
        with open(os.path.join(cwd_dir, "leaf.json"), "w") as f:
            json.dump({"val": "wrong_cwd"}, f)
        with open(os.path.join(dir_b, "child.json"), "w") as f:
            json.dump({"flag": 1, "leaf": {"$ref": "leaf.json"}}, f)
        outer_path = os.path.join(dir_a, "outer.json")
        with open(outer_path, "w") as f:
            json.dump({"child": {"$ref": "../dir_b/child.json"}}, f)

        child = Argument(
            "child",
            dict,
            [
                Argument("flag", int),
                Argument("leaf", dict, [Argument("val", int)]),
            ],
            extra_check=lambda value: value["flag"] == 1,
        )
        root = Argument("root", dict, [child])

        original_cwd = os.getcwd()
        try:
            os.chdir(cwd_dir)
            root.check({"root": {"$ref": outer_path}}, allow_ref=True)
        finally:
            os.chdir(original_cwd)

    def test_ref_repeat_dict(self) -> None:
        """Repeat-dict arguments support $ref in check, normalize, and check()."""
        items_dir = os.path.join(self._tmpdir, "items_dir")
        os.mkdir(items_dir)
        with open(os.path.join(items_dir, "item1.json"), "w") as f:
            json.dump({"x": 1}, f)
        items_path = os.path.join(items_dir, "items.json")
        with open(items_path, "w") as f:
            json.dump(
                {
                    "item1": {"$ref": "item1.json"},
                    "item2": {},
                },
                f,
            )
        items_with_comment_path = os.path.join(items_dir, "items_comment.json")
        with open(items_with_comment_path, "w") as f:
            json.dump(
                {
                    "_comment": "ignored",
                    "item1": {"$ref": "item1.json"},
                    "item2": {},
                },
                f,
            )

        ca = Argument(
            "base",
            dict,
            [Argument("x", int, optional=True, default=7)],
            repeat=True,
            extra_check=lambda value: "item1" in value,
        )

        # Disabled by default for repeat-dict containers too.
        with self.assertRaises(ValueError):
            ca.check({"base": {"$ref": items_path}})
        with self.assertRaises(ValueError):
            ca.check_value({"$ref": items_path})
        with self.assertRaises(ValueError):
            ca.normalize_value({"$ref": items_path})

        ca.check({"base": {"$ref": items_path}}, allow_ref=True)
        normalized = ca.normalize(
            {"base": {"$ref": items_with_comment_path}},
            trim_pattern="_*",
            allow_ref=True,
        )
        self.assertEqual(
            normalized,
            {"base": {"item1": {"x": 1}, "item2": {"x": 7}}},
        )
        normalized_val = ca.normalize_value(
            {"$ref": items_with_comment_path},
            trim_pattern="_*",
            allow_ref=True,
        )
        self.assertEqual(
            normalized_val,
            {"item1": {"x": 1}, "item2": {"x": 7}},
        )
        checked = check(ca, {"$ref": items_with_comment_path}, allow_ref=True)
        self.assertEqual(checked, {"item1": {"x": 1}, "item2": {"x": 7}})

    def test_ref_normalize_without_other_transforms(self) -> None:
        """normalize/normalize_value resolve $ref even when alias/default/trim are off."""
        ref_path = self._write_json("ref_noop_norm.json", {"sub1": 3})
        ca = Argument("base", dict, [Argument("sub1", int)])

        self.assertEqual(
            ca.normalize(
                {"base": {"$ref": ref_path}},
                do_alias=False,
                do_default=False,
                trim_pattern=None,
                allow_ref=True,
            ),
            {"base": {"sub1": 3}},
        )
        self.assertEqual(
            ca.normalize_value(
                {"$ref": ref_path},
                do_alias=False,
                do_default=False,
                trim_pattern=None,
                allow_ref=True,
            ),
            {"sub1": 3},
        )


if __name__ == "__main__":
    unittest.main()
