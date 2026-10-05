"""Bounded document and Decimal tools; no arbitrary expression execution."""

from decimal import Decimal, DecimalException, ROUND_HALF_UP, localcontext
from uuid import uuid4

AMOUNT_UNITS = {"元": Decimal(1), "千元": Decimal(1000), "万元": Decimal(10000),
                "百万元": Decimal(1000000), "亿元": Decimal(100000000)}
ALLOWED_OPERATIONS = {"add", "subtract", "multiply", "divide", "percentage", "growth_rate"}


def number(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError("A finite decimal number is required")
    text = str(value)
    if len(text) > 80 or "," in text:
        raise ValueError("Use a numeric string without thousands separators, at most 80 chars")
    try:
        result = Decimal(text)
    except DecimalException as error:
        raise ValueError("Invalid decimal number") from error
    if not result.is_finite() or abs(result) > Decimal("1e24"):
        raise ValueError("Number must be finite with magnitude <= 1e24")
    if result and abs(result) < Decimal("1e-24"):
        raise ValueError("Nonzero number magnitude must be >= 1e-24")
    return result


def numeric_string(value):
    if not value.is_finite() or abs(value) > Decimal("1e48"):
        raise ValueError("Result exceeds supported magnitude")
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def convert_amount(value, from_unit, to_unit):
    if from_unit not in AMOUNT_UNITS or to_unit not in AMOUNT_UNITS:
        raise ValueError("Unsupported amount unit")
    with localcontext() as context:
        context.prec = 40
        return numeric_string(number(value) * AMOUNT_UNITS[from_unit] / AMOUNT_UNITS[to_unit])


def deterministic_calculate(operation, operands, unit="数值", decimal_places=None):
    if operation not in ALLOWED_OPERATIONS:
        raise ValueError("Unsupported operation")
    if decimal_places is not None and (type(decimal_places) is not int or not 0 <= decimal_places <= 10):
        raise ValueError("decimal_places must be an integer 0..10, or omitted")
    if unit not in set(AMOUNT_UNITS) | {"数值", "%"}:
        raise ValueError("Unsupported input unit")
    if not isinstance(operands, list) or not 2 <= len(operands) <= 10:
        raise ValueError("operands must contain 2..10 numbers")
    if operation not in {"add", "multiply"} and len(operands) != 2:
        raise ValueError("This operation requires exactly two operands")
    values = [number(value) for value in operands]
    with localcontext() as context:
        context.prec = 80
        if operation == "add":
            result = sum(values, Decimal(0))
        elif operation == "multiply":
            result = Decimal(1)
            for value in values:
                result *= value
        elif operation == "subtract":
            result = values[0] - values[1]
        else:
            if values[1] == 0:
                raise ValueError("Denominator cannot be zero")
            if operation == "divide":
                result = values[0] / values[1]
            elif operation == "percentage":
                result = values[0] / values[1] * 100
            else:
                if values[1] < 0:
                    raise ValueError("Financial growth rate needs a positive previous value")
                result = (values[0] - values[1]) / values[1] * 100
        original = numeric_string(result)
        if decimal_places is not None:
            result = result.quantize(Decimal(1).scaleb(-decimal_places), rounding=ROUND_HALF_UP)
        return {"result": numeric_string(result), "unrounded_result": original,
                "decimal_places": decimal_places, "rounding": "ROUND_HALF_UP",
                "unit": "%" if operation in {"percentage", "growth_rate"} else unit,
                "input_unit": unit}


class ToolService:
    def __init__(self, catalog, allowed_doc_ids, store, task_id, session_id):
        catalog.list_documents(allowed_doc_ids)
        self.catalog = catalog
        self.allowed_doc_ids = list(allowed_doc_ids)
        self.store = store
        self.task_id = task_id
        self.session_id = session_id
        self.evidence = {}
        self.calculations = {}

    def _check_document(self, doc_id):
        if doc_id not in self.allowed_doc_ids:
            raise ValueError("Document is outside this task's selected materials")

    def _check_evidence(self, evidence_ids):
        if not isinstance(evidence_ids, list) or len(evidence_ids) > 20:
            raise ValueError("evidence_ids must be a list of at most 20 references")
        if any(item not in self.evidence for item in evidence_ids):
            raise ValueError("Evidence must have been read in this task")

    def dispatch(self, name, args):
        try:
            if not isinstance(args, dict):
                raise ValueError("Tool arguments must be an object")
            if name == "list_documents":
                if args:
                    raise ValueError("list_documents takes no arguments")
                result = {"ok": True, "documents": self.catalog.list_documents(self.allowed_doc_ids)}
            elif name in {"find_document_pages", "read_document_fragment"}:
                self._check_document(args.get("doc_id"))
                if name == "find_document_pages":
                    result = self.catalog.find_pages(**args)
                else:
                    result = self.catalog.read_fragment(**args)
                    self.evidence[result["evidence_id"]] = result
            elif name == "convert_unit":
                if set(args) - {"value", "from_unit", "to_unit", "evidence_ids"}:
                    raise ValueError("Unexpected unit conversion argument")
                evidence_ids = args.get("evidence_ids", [])
                self._check_evidence(evidence_ids)
                value = convert_amount(args["value"], args["from_unit"], args["to_unit"])
                result = {"ok": True, "operation": name, "operands": [str(args["value"])],
                          "result": value, "unit": args["to_unit"],
                          "from_unit": args["from_unit"], "to_unit": args["to_unit"],
                          "evidence_ids": evidence_ids, "calculation_id": "calc_" + uuid4().hex}
                self.calculations[result["calculation_id"]] = result
            elif name == "calculate":
                if set(args) - {"operation", "operands", "unit", "evidence_ids", "decimal_places"}:
                    raise ValueError("Unexpected calculation argument")
                evidence_ids = args.get("evidence_ids", [])
                self._check_evidence(evidence_ids)
                result = {"ok": True, **deterministic_calculate(
                    args["operation"], args["operands"], args.get("unit", "数值"),
                    args.get("decimal_places")),
                    "operation": args["operation"], "operands": [str(v) for v in args["operands"]],
                    "evidence_ids": evidence_ids, "calculation_id": "calc_" + uuid4().hex}
                self.calculations[result["calculation_id"]] = result
            else:
                raise ValueError("Unknown tool")
        except (ValueError, TypeError, KeyError, DecimalException) as error:
            result = {"ok": False, "error": {"code": "invalid_tool_input", "message": str(error)}}
        evidence = result if name == "read_document_fragment" and result.get("ok") else None
        event_id = self.store.record_event(
            self.task_id, self.session_id, "tool", name, arguments=args, result=result,
            evidence=evidence, error=result.get("error"))
        if result.get("calculation_id"):
            self.store.record_event(self.task_id, self.session_id, "calculation", name,
                                    arguments=args, result=result, evidence=result["evidence_ids"])
        result["event_id"] = event_id
        return result

    def as_langchain_tools(self):
        from langchain_core.tools import tool

        @tool
        def list_documents() -> dict:
            """列出本次任务明确选定的资料，公司、报告期、来源和PDF页数。"""
            return self.dispatch("list_documents", {})

        @tool
        def find_document_pages(doc_id: str, keyword: str, max_results: int = 5) -> dict:
            """在一个指定文档内按原文字词定位页码。片段只是导航，需再读取完整表头。"""
            return self.dispatch("find_document_pages", {"doc_id": doc_id, "keyword": keyword,
                                                         "max_results": max_results})

        @tool
        def read_document_fragment(doc_id: str, pdf_page: int, start_line: int = 1,
                                   max_lines: int = 80) -> dict:
            """读取指定PDF页的原文及单位，页/行从1计数，最多80行；返回可引用evidence_id。"""
            return self.dispatch("read_document_fragment", {"doc_id": doc_id, "pdf_page": pdf_page,
                                                            "start_line": start_line,
                                                            "max_lines": max_lines})

        @tool
        def convert_unit(value: str, from_unit: str, to_unit: str,
                         evidence_ids: list[str] | None = None) -> dict:
            """金额单位换算，只允许元/千元/万元/百万元/亿元；值不含逗号，依据本次读取证据。"""
            return self.dispatch("convert_unit", {"value": value, "from_unit": from_unit,
                                                  "to_unit": to_unit,
                                                  "evidence_ids": evidence_ids or []})

        @tool
        def calculate(operation: str, operands: list[str], unit: str = "数值",
                      evidence_ids: list[str] | None = None,
                      decimal_places: int | None = None) -> dict:
            """确定性运算add/subtract/multiply/divide/percentage/growth_rate。

            operands先统一unit，无隐式换算。percentage=[分子,分母]*100；
            growth_rate=[本期,上期]计算(本期-上期)/上期*100。decimal_places可限定0..10位半入舍入。
            返回calculation_id，并保留unrounded_result。题目要求两位时传decimal_places=2。
            """
            return self.dispatch("calculate", {"operation": operation, "operands": operands,
                                               "unit": unit, "evidence_ids": evidence_ids or [],
                                               "decimal_places": decimal_places})

        return [list_documents, find_document_pages, read_document_fragment, convert_unit, calculate]
