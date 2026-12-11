#! /usr/bin/python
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
import argparse
import time
import os
import signal
import sys
import json
import re
import yaml
import logging
from pprint import pprint
import assurancelogger 
import xml.etree.ElementTree as ET

from LogHandler import LogHandler
from semantic_matching import extract_labels, replace_labels
from util import transform_log, exists_by_label, get_ancestors, compare_ele, add_start_end, combine_sub_trees
from tester import run_tests
from reqparser import parse_requirements, parse_req
from verificationAST import verify

logger = logging.getLogger("Top Level")
log = []
handler = LogHandler(log)
logging.basicConfig(
            level=logging.INFO,
            # The following Format is recommended for debugging
            format='%(asctime)s.%(msecs)03d - %(name)s - %(funcName)s - %(message)s',
            ## Handler for local logging below
            handlers=[handler 
            ],
            force=True
        )


parser = argparse.ArgumentParser()

parser.add_argument('process', help="Path to the process tree .xml file")
parser.add_argument('-semantic', action='store_true', help="Enable semantic matching for activity label resolution")
parser.add_argument('-log', action='store_true', help="Enable printing of the entire yaml log")
args = parser.parse_args()

## File Loading
xml_tree = ET.parse(args.process)

## data preparation
namespace1 = {"ns0": "http://cpee.org/ns/description/1.0"}
namespace2 = {"ns1": "http://cpee.org/ns/properties/2.0"} 

req = xml_tree.find('.//ns1:requirements', namespace2)
xml = xml_tree.find('.//ns0:description', namespace1)
if req is None or req.text is None:
    raise ValueError("No requirements found in input XML under properties namespace")
requirements = parse_requirements(req.text)

# Semantic matching can be enabled via command-line flag or XML attribute
semantic_matching = args.semantic
if not semantic_matching:
    semantic_matching_attr = xml_tree.find('.//ns1:attributes/ns1:semantic_matching', namespace2)
    if semantic_matching_attr is not None and semantic_matching_attr.text:
        semantic_matching = semantic_matching_attr.text.strip().lower() == 'true'

labels_data = {'labels': [], 'embeddings': None}
if semantic_matching:
    logger.info("Semantic matching is enabled for this dataset")
    labels_data = extract_labels(xml)

xml = add_start_end(xml)
xml = combine_sub_trees(xml)
## Check if combining sub trees reduces assurance level
pre_parsing_assurance = logger.get_assurance_level()
logger.info(f"The global assurance level is {pre_parsing_assurance}")
logger.reset_assurance_level()
verified_requirements = []
for tag, req in requirements.items():
    # Inject the tree argument once, then match labels once, as in subscriber.py
    req = parse_req(req)
    if semantic_matching:
        req = replace_labels(req, labels_data, verbose=True)
    logger.info(f"Verifying Requirement {tag}: {req}")
    result, assurance = verify(req, tree=xml)
    ## Message with Assurance Level
    message = f"Requirement {tag} is {bool(result)} with assurance level {assurance}"
    ## Message without Assurance level
    ##message = f"Result: Requirement R{counter} is {bool(result)}"
    logger.info(message)
    verified_requirements.append((result, assurance, message))
    logger.reset_assurance_level()
logger.info(f"Currently required activities for the process are: {logger.get_activities()}")
logger.info(f"Currently missing activities for the process are: {logger.get_missing_activities()}")
xes_log = transform_log(log)
pprint(xes_log, sort_dicts=False, width=120)
