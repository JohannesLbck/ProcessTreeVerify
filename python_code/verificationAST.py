#    Copyright (C) <2025>  <Johannes Löbbecke>
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU General Public License as published by
#    the Free Software Foundation, either version 3 of the License, or
#    (at your option) any later version.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU General Public License for more details.
#
#    You should have received a copy of the GNU General Public License
#    along with this program.  If not, see <https://www.gnu.org/licenses/>.
import ast
import operator
import logging
from annotated_verification import *
VERIFICATION_FUNCTIONS = {
    "exists": exists,
    "absence": absence,
    "leads_to": leads_to,
    "precedence": precedence,
    "leads_to_absence": leads_to_absence,
    "precedence_absence": precedence_absence,
    "parallel": parallel,
    "executed_by": executed_by,
    "executed_by_identify": executed_by_identify,
    "executed_by_return": executed_by_return,
    "directly_follows": directly_follows,
    "send_exist": send_exist,
    "send": send_exist,
    "receive": receive_exist,
    "receive_exist": receive_exist,
    "activity_sends": activity_sends,
    "activity_receives": activity_receives,
    "min_time_between": min_time_between,
    "by_due_date_annotated": by_due_date_annotated,
    "by_due_date_explicit": by_due_date_explicit,
    "by_due_date": by_due_date,
    "recurring": recurring,
    "max_time_between": max_time_between,
    "data_value_alternative": condition,
    "data_value_alternative_directly_follows": condition_directly_follows,
    "data_value_alternative_eventually_follows": condition_eventually_follows,
    "condition": condition,
    "condition_directly_follows": condition_directly_follows,
    "condition_eventually_follows": condition_eventually_follows,
    "data_leads_to_absence": data_leads_to_absence,
    "loop": loop,
    "timed_alternative": timed_alternative,
    "failure_directly_follows": failure_directly_follows,
    "failure_eventually_follows": failure_eventually_follows,
    "exclusive": exclusive,
}
COMPARISON_OPERATORS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.Is: operator.is_,
    ast.IsNot: operator.is_not,
    ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b,
}
logger = logging.getLogger(__name__)
class MethodValidator(ast.NodeVisitor):
    ALLOWED_NODES = (
        ast.Expression,
        ast.Call,
        ast.Name,
        ast.Load,
        ast.Constant,
        ast.BoolOp,
        ast.And,
        ast.Or,
        ast.UnaryOp,
        ast.Not,
        ast.USub,
        ast.UAdd,
        ast.Compare,
        ast.keyword,
        ast.List,
        ast.Tuple,
        *COMPARISON_OPERATORS.keys(),
    )
    def generic_visit(self, node):
        if not isinstance(node, self.ALLOWED_NODES):
            raise ValueError(f"Expression type {type(node).__name__} is not allowed!")
        super().generic_visit(node)
    def visit_Call(self, node):
        if not isinstance(node.func, ast.Name):
            raise ValueError("Only named functions are allowed!")
        if node.func.id not in VERIFICATION_FUNCTIONS:
            raise ValueError(f"Function {node.func.id} is not allowed!")
        if any(keyword.arg is None for keyword in node.keywords):
            raise ValueError("Keyword unpacking is not allowed!")
        self.generic_visit(node)
    def visit_Attribute(self, node):
        raise ValueError("Attribute access is not allowed!")
class EvidenceHandler(logging.Handler):
    def __init__(self):
        super().__init__(logging.INFO)
        self.records = []
    def emit(self, record):
        self.records.append({
            "level": record.levelname,
            "message": record.getMessage(),
        })
class EvaluationResult:
    def __init__(self, value, evidence=None, undefined=False):
        self.value = value
        self.evidence = evidence if evidence is not None else []
        self.undefined = undefined
    def __bool__(self):
        if self.undefined:
            return False
        if isinstance(self.value, ET.Element):
            return True
        return bool(self.value)
class ConstraintEvaluator:
    def __init__(self, environment, handler, exhaustive=True):
        self.environment = environment
        self.handler = handler
        self.exhaustive = exhaustive
        self.constraints = []
    def unique_evidence(self, evidence):
        return list(dict.fromkeys(evidence))
    def warning_evidence(self, records):
        return [
            record["message"]
            for record in records
            if record["level"] in {"WARNING", "ERROR", "CRITICAL"}
        ]
    def evaluate(self, node):
        if isinstance(node, ast.Expression):
            return self.evaluate(node.body)
        if isinstance(node, ast.Constant):
            return EvaluationResult(node.value)
        if isinstance(node, ast.Name):
            if node.id not in self.environment:
                raise ValueError(f"Unknown variable {node.id}!")
            return EvaluationResult(self.environment[node.id])
        if isinstance(node, ast.List):
            results = [self.evaluate(item) for item in node.elts]
            return EvaluationResult(
                [result.value for result in results],
                self.unique_evidence([
                    message
                    for result in results
                    for message in result.evidence
                ])
            )
        if isinstance(node, ast.Tuple):
            results = [self.evaluate(item) for item in node.elts]
            return EvaluationResult(
                tuple(result.value for result in results),
                self.unique_evidence([
                    message
                    for result in results
                    for message in result.evidence
                ])
            )
        if isinstance(node, ast.Call):
            return self.evaluate_call(node)
        if isinstance(node, ast.BoolOp):
            return self.evaluate_boolean(node)
        if isinstance(node, ast.Compare):
            return self.evaluate_comparison(node)
        if isinstance(node, ast.UnaryOp):
            result = self.evaluate(node.operand)
            if isinstance(node.op, ast.Not):
                if result.undefined:
                    return EvaluationResult(False, result.evidence, True)
                return EvaluationResult(not bool(result), result.evidence)
            if isinstance(node.op, ast.USub):
                return EvaluationResult(-result.value, result.evidence)
            if isinstance(node.op, ast.UAdd):
                return EvaluationResult(+result.value, result.evidence)
        raise ValueError(f"Unsupported expression type {type(node).__name__}!")
    def evaluate_call(self, node):
        arguments = [self.evaluate(arg) for arg in node.args]
        keywords = {
            keyword.arg: self.evaluate(keyword.value)
            for keyword in node.keywords
        }
        argument_evidence = [
            message
            for result in arguments + list(keywords.values())
            for message in result.evidence
        ]
        function = VERIFICATION_FUNCTIONS[node.func.id]
        start = len(self.handler.records)
        value = function(
            *[result.value for result in arguments],
            **{
                name: result.value
                for name, result in keywords.items()
            }
        )
        records = self.handler.records[start:]
        evidence = self.unique_evidence(
            argument_evidence + [
                record["message"]
                for record in records
            ]
        )
        result = EvaluationResult(value, evidence)
        self.constraints.append({
            "constraint": ast.unparse(node),
            "compliant": bool(result),
            "evidence": evidence,
        })
        return result
    def evaluate_boolean(self, node):
        results = []
        is_and = isinstance(node.op, ast.And)
        for operand in node.values:
            result = self.evaluate(operand)
            results.append(result)
            if not self.exhaustive:
                if is_and and not bool(result):
                    break
                if not is_and and bool(result):
                    break
        if is_and:
            compliant = all(bool(result) for result in results)
            relevant = results if compliant else [
                result for result in results if not bool(result)
            ]
            undefined = (
                not compliant
                and any(result.undefined for result in results)
                and not any(
                    not bool(result) and not result.undefined
                    for result in results
                )
            )
        else:
            compliant = any(bool(result) for result in results)
            relevant = [
                result for result in results if bool(result)
            ] if compliant else results
            undefined = (
                not compliant
                and any(result.undefined for result in results)
            )
        evidence = self.unique_evidence([
            message
            for result in relevant
            for message in result.evidence
        ])
        return EvaluationResult(compliant, evidence, undefined)
    def evaluate_comparison(self, node):
        left = self.evaluate(node.left)
        results = []
        for comparison_operator, comparator in zip(node.ops, node.comparators):
            right = self.evaluate(comparator)
            evidence = self.unique_evidence(
                left.evidence + right.evidence
            )
            resource_comparison = any(
                isinstance(expression, ast.Call)
                and isinstance(expression.func, ast.Name)
                and expression.func.id == "executed_by_return"
                for expression in [node.left, *node.comparators]
            )
            if resource_comparison and (
                left.value is None or right.value is None
            ):
                message = (
                    "Resource comparison cannot be verified because "
                    "one or both required resources could not be identified."
                )
                logger.info(message)
                evidence.append(message)
                result = EvaluationResult(False, evidence, True)
            else:
                operation = COMPARISON_OPERATORS[type(comparison_operator)]
                compliant = operation(left.value, right.value)
                if not compliant:
                    message = f'Comparison "{ast.unparse(node)}" is not satisfied.'
                    logger.info(message)
                    evidence.append(message)
                result = EvaluationResult(compliant, evidence)
            results.append(result)
            left = right
            if not self.exhaustive and not bool(result):
                break
        compliant = all(bool(result) for result in results)
        relevant = results if compliant else [
            result for result in results if not bool(result)
        ]
        evidence = self.unique_evidence([
            message
            for result in relevant
            for message in result.evidence
        ])
        undefined = (
            not compliant
            and any(result.undefined for result in results)
            and not any(
                not bool(result) and not result.undefined
                for result in results
            )
        )
        self.constraints.append({
            "constraint": ast.unparse(node),
            "compliant": compliant,
            "evidence": evidence,
        })
        return EvaluationResult(compliant, evidence, undefined)
def verify(expression, exhaustive=True, return_evidence=False, **kwargs):
    eval_tree = ast.parse(expression, mode="eval")
    validator = MethodValidator()
    validator.visit(eval_tree)
    handler = EvidenceHandler()
    root_logger = logging.getLogger()
    root_logger.addHandler(handler)
    try:
        evaluator = ConstraintEvaluator(kwargs, handler, exhaustive)
        result = evaluator.evaluate(eval_tree)
        assurance_level = logger.get_assurance_level()
        evidence = evaluator.unique_evidence(
            result.evidence + evaluator.warning_evidence(handler.records)
        )
        evaluation = bool(result)
        if return_evidence:
            return evaluation, assurance_level, evidence
        return evaluation, assurance_level
    finally:
        root_logger.removeHandler(handler)