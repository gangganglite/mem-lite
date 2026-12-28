"""纯标准库的实验契约检查，主项目无需导入参考 SDK。"""

import json
import math
from copy import deepcopy
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from comparison.scenarios import NAMES

PREFIX = "MEMLITE_PROGRESS "
INITIAL = "MEMLITE_INITIAL "
FIELDS = ("vectors", "history", "messages", "embed", "embed_batch", "llm")
VERSION = "2.2.1"
REVISION = "01e71093f862b7a76d83384433f7be3a955da06e"


class Incomplete(RuntimeError):
    """来源或过程不足以得出一致性结论。"""


class Difference(AssertionError):
    def __init__(self, step, path, expected, actual, pair=""):
        self.step = step
        self.detail = (path, expected, actual)
        super().__init__(
            f"{pair} 存在差异，步骤 {step:02} {NAMES[step - 1]}，{path}，预期 {expected!r}，实际 {actual!r}"
        )


def check_state(state, where, fields=FIELDS):
    if (
        not isinstance(state, dict)
        or set(state) != set(fields)
        or any(type(n) is not int or n < 0 for n in state.values())
    ):
        raise Incomplete(f"{where} 计数不完整或类型非法")
    return state


def _unique(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise Incomplete(f"重复键 {key}")
        obj[key] = value
    return obj


def _finite(raw):
    value = float(raw)
    if not math.isfinite(value):
        raise Incomplete("非有限数")
    return value


def decode(raw):
    try:
        return json.loads(raw, object_pairs_hook=_unique, parse_float=_finite, parse_constant=_finite)
    except (ValueError, TypeError) as exc:
        raise Incomplete(f"无法解析记录，{exc}") from exc


def check_snapshot(data):
    if (
        not isinstance(data, dict)
        or set(data) != {"version", "commit", "cases"}
        or data["version"] != VERSION
        or data["commit"] != REVISION
    ):
        raise Incomplete("参考来源无法确认")
    check_cases(data["cases"], NAMES, FIELDS)


def check_cases(cases, names, state_fields):
    if not isinstance(cases, dict):
        raise Incomplete("缺少场景记录")
    for i, name in enumerate(names, 1):
        entry = cases.get(name)
        if not isinstance(entry, dict):
            raise Incomplete(f"缺少步骤 {i:02} {name}，最后连续完成 {i - 1:02}")
        fields = set(entry) - {"method", "input", "state"}
        if (
            fields not in ({"output"}, {"error"})
            or not isinstance(entry.get("input"), dict)
            or not isinstance(entry.get("method"), str)
        ):
            raise Incomplete(f"步骤 {i:02} {name} 记录字段损坏")
        if "error" in entry:
            error = entry["error"]
            if (
                not isinstance(error, dict)
                or set(error) != {"type", "message"}
                or not all(isinstance(v, str) for v in error.values())
            ):
                raise Incomplete(f"步骤 {i:02} 异常信息损坏")
        check_state(entry.get("state"), name, state_fields)
    if len(cases) != len(names):
        raise Incomplete("含有额外场景")


def parse(raw):
    data = decode(raw)
    check_snapshot(data)
    return data


def progress_events(log):
    for line in log.splitlines():
        if line.startswith(PREFIX):
            event = decode(line[len(PREFIX) :])
            if (
                not isinstance(event, dict)
                or type(event.get("step")) is not int
                or event.get("phase") not in ("start", "done")
                or not isinstance(event.get("name"), str)
            ):
                raise Incomplete("无效进度事件")
            yield event["step"], event["name"], event["phase"]


def check_progress(log):
    events = [line for line in log.splitlines() if line.startswith((PREFIX, INITIAL))]
    if not events or not events[0].startswith(INITIAL):
        raise Incomplete("缺少第一步之前的初始读数")
    lines = [line[len(INITIAL) :] for line in events if line.startswith(INITIAL)]
    if len(lines) != 1 or any(check_state(decode(lines[0]), "初始").values()):
        raise Incomplete("缺少初始全零证据")
    expected = [(i, name, phase) for i, name in enumerate(NAMES, 1) for phase in ("start", "done")]
    actual = list(progress_events(log))
    for index, event in enumerate(expected):
        if index >= len(actual) or actual[index] != event:
            if len(actual) != len(expected) or set(actual) != set(expected):
                raise Incomplete(f"步骤 {event[0]:02} 进度不完整，最后连续完成 {index // 2:02}")
            raise Difference(event[0], "progress", event, actual[index])
    if len(actual) != len(expected):
        raise Incomplete("进度包含额外事件")


class Timeline:
    """用相对顺序给时刻编号，晚出现的异常时刻不能改写前面的编号。"""

    def __init__(self):
        self.ranks = {}

    def alias(self, value):
        if not isinstance(value, str):
            raise Incomplete(f"时间格式无效 {value!r}")
        try:
            if value.startswith("t"):
                moment = Decimal(value[1:])
                if not moment.is_finite():
                    raise ValueError
            else:
                moment = datetime.fromisoformat(value)
                if moment.tzinfo is None:
                    raise ValueError
                moment = moment.astimezone(UTC)
            if moment not in self.ranks:
                # 递增时生成 t1、t2…，插入两个已知时刻之间时取中点。
                left = max((r for t, r in self.ranks.items() if t < moment), default=Decimal(0))
                right = min((r for t, r in self.ranks.items() if t > moment), default=left + 2)
                self.ranks[moment] = (left + right) / 2
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise Incomplete(f"时间格式或时区无效 {value!r}") from exc
        return f"t{self.ranks[moment]}"


def normalize(records):
    """只在副本的已知身份字段建立别名。元数据和用户标识保持原值。"""
    return normalize_cases(records, NAMES)


def normalize_cases(records, names):
    result = deepcopy(records)
    ids = {}
    times = Timeline()

    def rename(row, key, create=False):
        if key not in row:
            return
        value = row[key]
        if not isinstance(value, str) or not value:
            return
        if create and value not in ids:
            ids[value] = f"id{len(ids) + 1}"
        row[key] = ids.get(value, f"未知引用({value})")

    for name in names:
        entry = result[name]
        rename(entry["input"], "memory_id")
        output = entry.get("output")
        if output is None:
            continue
        method = entry["method"]
        if isinstance(output, dict):
            rows = output.get("results", [output])
        else:
            rows = output
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise Incomplete(f"{name} 输出结构损坏")
        for row in rows:
            rename(row, "id", method in ("add", "history"))
            rename(row, "memory_id")
        if method == "get_all":
            rows.sort(key=lambda row: str(row.get("id")))
        for row in rows:
            for field in ("created_at", "updated_at"):
                if row.get(field) is not None:
                    row[field] = times.alias(row[field])
    return result


SCORE_FIELDS = {"semantic_score", "bm25_score", "entity_boost", "raw_score", "max_possible_score", "final_score"}


def _score_path(path):
    # 只在搜索命中行本身和其评分明细使用容差。
    if len(path) < 4 or path[:2] != ("output", "results") or type(path[2]) is not int:
        return False
    return path[3:] == ("score",) or (len(path) == 5 and path[3] == "score_details" and path[4] in SCORE_FIELDS)


def _compare(step, method, expected, actual, path=()):
    def fail(keys, left, right):
        location = "".join(f"[{k}]" if isinstance(k, int) else f".{k}" for k in keys).lstrip(".")
        raise Difference(step, location, left, right)

    if method == "search" and _score_path(path) and all(type(n) in (float, int) for n in (expected, actual)):
        # 以十进制的 JSON 表示判断刚好等于容差的边界。
        if abs(Decimal(str(expected)) - Decimal(str(actual))) > Decimal("0.000001"):
            fail(path, expected, actual)
        return
    if type(expected) is not type(actual):
        fail(path, expected, actual)
    if isinstance(expected, dict):
        keys = (
            sorted(expected.keys() | actual.keys(), key=lambda key: (key != "id", key))
            if path
            else ("method", "input", "output", "error", "state")
        )
        for key in keys:
            if (key in expected) != (key in actual):
                fail((*path, key), expected.get(key, "<缺失>"), actual.get(key, "<缺失>"))
            if key in expected:
                _compare(step, method, expected[key], actual[key], (*path, key))
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            fail((*path, "length"), len(expected), len(actual))
        for index, (left, right) in enumerate(zip(expected, actual)):
            _compare(step, method, left, right, (*path, index))
    elif expected != actual:
        fail(path, expected, actual)


def compare(expected, actual):
    check_snapshot(expected)
    check_snapshot(actual)
    compare_cases(expected["cases"], actual["cases"], NAMES)


def compare_cases(expected, actual, names):
    left, right = normalize_cases(expected, names), normalize_cases(actual, names)
    for step, (name, a, b) in enumerate(zip(names, left, right), 1):
        if name != a or name != b:
            raise Difference(step, "场景顺序", name, a if a != name else b)
        _compare(step, left[name]["method"], left[name], right[name])


def verify_rounds(baseline, first, second):
    """每轮均与候选比较，再直接比较两轮。评分容差不具传递性。"""
    for label, data in (("候选", baseline), ("第 1 轮", first), ("第 2 轮", second)):
        try:
            check_snapshot(data)
        except Incomplete as exc:
            raise Incomplete(f"{label}，{exc}") from exc
    errors = []
    reports = []
    for pair, a, b in (
        ("候选与第 1 轮", baseline, first),
        ("候选与第 2 轮", baseline, second),
        ("第 1 轮与第 2 轮", first, second),
    ):
        try:
            compare(a, b)
        except Difference as exc:
            errors.append(Difference(exc.step, *exc.detail, pair))
        else:
            reports.append(f"{pair}一致")
    if errors:
        raise min(errors, key=lambda error: error.step)
    return f"Mem0 {VERSION} {REVISION}，两轮各 {len(NAMES)} 步，" + "，".join(reports)
