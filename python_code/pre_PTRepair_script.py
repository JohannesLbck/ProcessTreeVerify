#!/usr/bin/env python3
# Copyright (C) 2025 Johannes Löbbecke
#
# This program is free software: you can redistribute it
# and/or modify it under the terms of the GNU General
# Public License as published by the Free Software
# Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will
# be useful, but WITHOUT ANY WARRANTY; without even
# the implied warranty of MERCHANTABILITY or FITNESS
# FOR A PARTICULAR PURPOSE.
#
# See <https://www.gnu.org/licenses/>.
#
# Modified for local batch compliance verification,
# aligned with the current subscriber.py implementation.
import argparse
import json
import logging
import uuid
import yaml
import xml.etree.ElementTree as ET
import assurancelogger
from share import config
from LogHandler import LogHandler
from semantic_matching import extract_labels, replace_labels
from util import (
    transform_log,
    add_start_end,
    combine_sub_trees
)
from reqparser import parse_requirements, parse_req
from verificationAST import verify
# ============================================================
# LOGGING
# ============================================================
logger = logging.getLogger("Top Level")
log = []
handler = LogHandler(log)
logging.basicConfig(
    level=logging.INFO,
    format=(
        "%(asctime)s.%(msecs)03d - "
        "%(name)s - %(funcName)s - %(message)s"
    ),
    handlers=[handler],
    force=True
)
# ============================================================
# COMMAND-LINE ARGUMENTS
# ============================================================
parser = argparse.ArgumentParser(
    description="Local ProcessTreeVerify compliance verification"
)
parser.add_argument(
    "process",
    help="Path to the process tree XML file"
)
parser.add_argument(
    "-semantic",
    action="store_true",
    help="Enable semantic matching for activity label resolution"
)
parser.add_argument(
    "-log",
    action="store_true",
    help="Enable printing of the entire YAML compliance log"
)
parser.add_argument(
    "--instance-id",
    type=int,
    default=1,
    help="Numeric process instance ID"
)
args = parser.parse_args()
# ============================================================
# VERIFICATION IDENTIFIERS
# ============================================================
call_id = str(uuid.uuid4())
instance_uuid = str(uuid.uuid4())
# ============================================================
# FILE LOADING
# ============================================================
xml_tree = ET.parse(args.process)
# ============================================================
# XML NAMESPACES
# ============================================================
namespace1 = {
    "ns0": "http://cpee.org/ns/description/1.0"
}
namespace2 = {
    "ns1": "http://cpee.org/ns/properties/2.0"
}
# ============================================================
# EXTRACT PROCESS DESCRIPTION AND REQUIREMENTS
# ============================================================
requirements_node = xml_tree.find(
    ".//ns1:requirements",
    namespace2
)
xml = xml_tree.find(
    ".//ns0:description",
    namespace1
)
if requirements_node is None or not requirements_node.text:
    raise ValueError(
        "No requirements found in input XML "
        "under properties namespace."
    )
if xml is None:
    raise ValueError(
        "No process description found in input XML."
    )
requirements_text = requirements_node.text
# ============================================================
# SEMANTIC MATCHING
# ============================================================
# Preserve support for both command-line activation
# and the semantic_matching XML attribute.
semantic_matching = args.semantic
if not semantic_matching:
    semantic_matching_attr = xml_tree.find(
        ".//ns1:attributes/ns1:semantic_matching",
        namespace2
    )
    if (
        semantic_matching_attr is not None
        and semantic_matching_attr.text
    ):
        semantic_matching = (
            semantic_matching_attr.text.strip().lower()
            == "true"
        )
labels = {
    "labels": [],
    "embeddings": None
}
if semantic_matching:
    logger.info(
        "Semantic matching is enabled. "
        "Results may be approximate."
    )
    try:
        labels = extract_labels(xml)
    except Exception as exc:
        semantic_matching = False
        logger.exception(
            f"Semantic matching initialization failed. "
            f"Falling back to exact label matching: {exc}"
        )
else:
    logger.info(
        "Semantic matching is disabled. "
        "Using exact label matching."
    )
# ============================================================
# PROCESS TREE PREPROCESSING
# ============================================================
# Same preprocessing sequence as subscriber.py.
config.set_id(args.instance_id)
xml = add_start_end(xml)
xml = combine_sub_trees(xml)
pre_parsing_assurance = logger.get_assurance_level()
logger.info(
    f"The global assurance level is "
    f"{pre_parsing_assurance}"
)
# ============================================================
# REQUIREMENT PARSING
# ============================================================
requirements = parse_requirements(requirements_text)
# The current subscriber expects a dictionary
# mapping requirement IDs to verification expressions.
if not isinstance(requirements, dict):
    raise TypeError(
        "Compliance requirements must be a JSON dictionary "
        "mapping requirement IDs to verification expressions."
    )
logger.reset_assurance_level()
# ============================================================
# COMPLIANCE VERIFICATION
# ============================================================
verified_requirements = []
verification_results = {}
violation_report = []
for tag, req in requirements.items():
    original_requirement = req
    logger.info(
        f"Verifying Requirement {tag}: {req}"
    )
    # --------------------------------------------------------
    # Verification using the current subscriber logic
    # --------------------------------------------------------
    try:
        if semantic_matching:
            req = replace_labels(
                req,
                labels
            )
        result, assurance, evidence = verify(
            req,
            tree=xml,
            exhaustive=True,
            return_evidence=True
        )
    except Exception as exc:
        # Fallback for expressions without explicit
        # tree arguments, as implemented in subscriber.py.
        logger.info(
            f"Initial verification of {tag} failed: {exc}. "
            f"Retrying with parse_req()."
        )
        req = parse_req(req)
        if semantic_matching:
            req = replace_labels(
                req,
                labels
            )
        result, assurance, evidence = verify(
            req,
            tree=xml,
            exhaustive=True,
            return_evidence=True
        )
    # --------------------------------------------------------
    # Verification result
    # --------------------------------------------------------
    # Collect evidence from the successful verification attempt.
    evidence = list(dict.fromkeys(evidence))
    compliant = bool(result)
    message = (
        f"Requirement {tag} is {compliant} "
        f"with assurance level {assurance}"
    )
    logger.info(message)
    # Preserve the subscriber's result structure.
    verified_requirements.append(
        (
            result,
            assurance,
            message
        )
    )
    # --------------------------------------------------------
    # Structured result for local experimental evaluation
    # --------------------------------------------------------
    report_entry = {
        "requirement_id": tag,
        "expression": original_requirement,
        "evaluated_expression": req,
        "compliant": compliant,
        "assurance": assurance,
        "message": message,
        "evidence": evidence
    }
    verification_results[tag] = report_entry
    # Store only violated requirements.
    if not compliant:
        violation_report.append({
            "requirement_id": tag,
            "requirement": req,
            "assurance": assurance,
            "evidence": evidence
        })
    # Same assurance reset as subscriber.py.
    logger.reset_assurance_level()
# ============================================================
# REQUIRED AND MISSING ACTIVITIES
# ============================================================
logger.info(
    f"Currently required activities for the process are: "
    f"{logger.get_activities()}"
)
logger.info(
    f"Currently missing activities for the process are: "
    f"{logger.get_missing_activities()}"
)
# Reset activity tracking as in subscriber.py.
logger.reset_activities()
logger.reset_missing_activities()
# ============================================================
# COMPLIANCE LOG GENERATION
# ============================================================
xes_log = transform_log(
    log,
    call_id,
    instance_uuid
)
log.clear()
if args.log:
    yaml_log = yaml.dump_all(
        xes_log,
        sort_keys=False,
        default_flow_style=False,
        explicit_start=True
    )
    print("\n===== COMPLIANCE LOG =====")
    print(yaml_log)
# ============================================================
# VERIFICATION SUMMARY
# ============================================================
print("\n===== VERIFICATION SUMMARY =====")
print(
    f"Total requirements: "
    f"{len(verification_results)}"
)
print(
    f"Compliant requirements: "
    f"{len(verification_results) - len(violation_report)}"
)
print(
    f"Violated requirements: "
    f"{len(violation_report)}"
)
print(
    f"Preprocessing assurance: "
    f"{pre_parsing_assurance}"
)
print(
    f"Semantic matching: "
    f"{semantic_matching}"
)
# ============================================================
# COMPLETE VERIFICATION REPORT
# ============================================================
print("\n===== VERIFICATION REPORT =====")
print(
    json.dumps(
        verification_results,
        indent=4,
        ensure_ascii=False
    )
)
# ============================================================
# VIOLATION REPORT
# ============================================================
# IMPORTANT:
# This report must remain the final output because
# the external evaluation script extracts everything
# after the violation report marker.
print("\n===== VIOLATION REPORT =====")
print(
    json.dumps(
        violation_report,
        indent=4,
        ensure_ascii=False
    )
)
