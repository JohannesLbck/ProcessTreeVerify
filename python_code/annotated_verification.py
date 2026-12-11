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
import logging
import re
from share import config
#from hashmap import constraints_t # Future Work :)
import xml.etree.ElementTree as ET
from util import *
from utils.general_util import readable
## Check util which is an interface to all other methods if you want all method names
## Load the Hashmap for run time voting
## This contains the verification using explicit, annotated verification, meaning the activities are identified by labels and resources
## are explicity annotated
namespace = {"ns0": "http://cpee.org/ns/description/1.0"}
data_decision_tags= [ ".//ns0:loop", ".//ns0:alternative"]
logger = logging.getLogger(__name__)
# Control Flow
## Existence: Checks if an activity a exists in the xml tree and returns the element or None, identifes by label, to identify using resource/data see below
def exists(tree, a, log_missing=True):
    if a is None:
        return None
    if isinstance(a, ET.Element):
        ## An element is only valid inside the scope it is checked against (e.g. a branch),
        ## otherwise composed patterns like condition_eventually_follows(cond, send_exist(...)) give false positives
        if a is tree or any(ele is a for ele in tree.iter()):
            return a
        return None
    elif a == "End Activity" or a == "end activity":
        return tree.find(".//ns0:end_activity", namespace)
    elif a == "Start Activity" or a == "start activity":
        return tree.find(".//ns0:start_activity", namespace)
    elif a == "terminate":
        return tree.find(".//ns0:terminate", namespace)
    else:
        logger.add_activity(a)
        a_ele = exists_by_label(tree, a)
        if log_missing:
            if a_ele is None:
                logger.info(f'Activity "{readable(a)}" is missing from the process.')
            else:
                logger.info(f'Activity "{readable(a)}" exists in the process.')
        return a_ele
## Absence: opposite of exists, returns a Boolean
def absence(tree, a):
    apath = exists(tree, a, log_missing=False)
    if apath is not None:
        logger.info(f'Activity "{readable(a)}" exists but is required to be absent.')
        return False
    logger.info(f'Activity "{readable(a)}" is absent from the process.')
    return True
## loop(tree, a): checks if an activity is in a loop, returns None or said loop element
def loop(tree, a):
    loops = tree.findall(".//ns0:loop", namespace)
    for loop in loops:
        apath = exists(loop, a, log_missing=False)
        if apath is not None:
            logger.info(f'Found Activity "{readable(a)}" in a loop {readable(loop)}')
            return loop
    logger.info(f'Activity "{readable(a)}" is not in a loop.')
    return None
def directly_follows(tree, a, b):
    if a is None or b is None:
        return False
    apath = exists(tree, a, log_missing=False)
    bpath = exists(tree, b, log_missing=False)
    if apath is not None:
        if bpath is not None:
            if a =="terminate":
                logger.info(f'terminate can never lead to another activity, "{readable(b)}" directly follows "{readable(a)}" is False')
                return False
            elif b == "terminate":
                bpaths = tree.findall(".//ns0:terminate", namespace)
                for bpath in bpaths:
                    ## For terminates only must directly follows is accepted, since can directly follows makes no sense
                    must = directly_follows_must(tree, apath, bpath)
                    if must:
                        logger.info(f'Found a terminate that directly follows "{readable(a)}"')
                        return True
                logger.info(f'Found no terminate that directly follows "{readable(a)}"')
                return False
            else:
                must = directly_follows_must(tree, apath, bpath)
                if must:
                    logger.info(f'Activity "{readable(b)}" directly follows Activity "{readable(a)}" is True')
                    return True
                else:
                    can = directly_follows_can(tree, apath, bpath)
                    if can:
                        logger.info(f'Activity "{readable(b)}" CAN directly follow "{readable(a)}": True, but does not have to')
                        return True
                    else:
                        logger.info(f'Activity "{readable(b)}" does not directly follow "{readable(a)}"')
                        return False
        else:
            logger.add_missing_activity(b)
            logger.info(f'Activity "{readable(b)}" is missing from the process.')
            return False
    else:
        logger.add_missing_activity(a)
        logger.info(f'Activity "{readable(a)}" is missing from the process.')
        return False
def exclusive(tree, a, b):
    if a is None or b is None:
        return False
    apath = exists(tree, a, log_missing=False)
    bpath = exists(tree, b, log_missing=False)
    if apath is not None:
        if bpath is not None:
            compare = compare_ele(tree, apath, bpath)
            if compare == 0:
                logger.info(f'Activity "{readable(a)}" and Activity "{readable(b)}" are on different exclusive branches')
                return True
            else:
                logger.info(f'Activity "{readable(a)}" and Activity "{readable(b)}" are not on different exclusive branches')
                return False
        else:
            logger.add_missing_activity(b)
            logger.info(f'Activity "{readable(b)}" is missing from the process.')
            return False
    else:
        logger.add_missing_activity(a)
        logger.info(f'Activity "{readable(a)}" is missing from the process.')
        return False
## Leads To: Checks if an activity a exists and if it does if the activity it leads to exists after
def leads_to(tree, a, b):
    if a is None:
        return True
    if b is None:
        return exists(tree, a, log_missing=False) is None
    apath = exists(tree, a, log_missing=False)
    bpath = exists(tree, b, log_missing=False)
    if apath is not None:
        if bpath is not None:
            compare = compare_ele(tree, apath, bpath)
            if compare == 0:
                logger.info(f'Activity "{readable(a)}" and Activity "{readable(b)}" are on different exclusive branches')
                return False
            elif compare == -1:
                logger.info(f'Activity "{readable(a)}" and Activity "{readable(b)}" are in parallel')
                return False
            elif compare == 1:
                logger.debug(f'Checking the exclusive branch relationship between "{readable(a)}" and "{readable(b)}".')
                ancestors_a, ancestors_b, shared = get_shared_ancestors(tree, apath, bpath)
                if any(elem.tag.endswith("choose") and elem not in shared for elem in ancestors_b):
                    logger.info(f'Activity "{readable(a)}" precedes "{readable(b)}", but "{readable(b)}" is not guaranteed to execute after "{readable(a)}" due to an unshared choice.')
                    return False
                logger.info(f'Activity "{readable(b)}" is guaranteed to execute after "{readable(a)}".')
                return True
            elif compare == 2:
                logger.info(f'Activity "{readable(b)}" is before Activity "{readable(a)}"')
                return False
        else:
            logger.info(f'Activity "{readable(b)}" is missing from the process.')
            return False
    else:
        logger.add_missing_activity(a)
        logger.info(f'Activity "{readable(a)}" is missing from the process.')
        return True
## leads_to_soft(tree, a, b): Alternative of leads to for condition checks, that accepts if they are in different exclusive branches
def leads_to_soft(tree, a, b):
    if a is None:
        return True
    if b is None:
        return exists(tree, a, log_missing=False) is None
    apath = exists(tree, a, log_missing=False)
    bpath = exists(tree, b, log_missing=False)
    if apath is not None:
        if bpath is not None:
            compare = compare_ele(tree, apath, bpath)
            if compare == 0:
                logger.info(f'Activity "{readable(a)}" and Activity "{readable(b)}" are on different exclusive branches')
                return True
            elif compare == -1:
                logger.info(f'Activity "{readable(a)}" and Activity "{readable(b)}" are in parallel')
                return False
            elif compare == 1:
                logger.debug(f'Activity "{readable(a)}" is before "{readable(b)}"; exclusive branch check omitted for data conditions.')
                return True
            elif compare == 2:
                logger.info(f'Activity "{readable(b)}" is before Activity "{readable(a)}"')
                return False
        else:
            logger.info(f'Activity "{readable(b)}" is missing from the process.')
            return False
    else:
        logger.add_missing_activity(a)
        logger.info(f'Activity "{readable(a)}" is missing from the process.')
        return True
## Precedence: Checks if an activity a exists, and if it does if the activity it requires as a precedence exists prior
def precedence(tree, a, b):
    if a is None:
        return True
    if b is None:
        return exists(tree, a, log_missing=False) is None
    a_ele= exists(tree, a, log_missing=False)
    b_ele = exists(tree, b, log_missing=False)
    if a_ele is not None:
        if b_ele is not None:
            compare = compare_ele(tree, a_ele, b_ele)
            if compare == 0:
                logger.info(f'Activities "{readable(a)}" and "{readable(b)}" are in different exclusive branches and accordingly cannot be compared using precedence')
                return False
            elif compare == -1:
                logger.info(f'Activities "{readable(a)}" and "{readable(b)}" are in parallel and accordingly cannot be compared using precedence')
                return False
            elif compare == 1:
                logger.info(f'Activity "{readable(a)}" was found before "{readable(b)}", so precedence "{readable(a)}" requires "{readable(b)}" before is False')
                return False
            elif compare == 2:
                logger.debug(f'Activity "{readable(b)}" was found before "{readable(a)}". Ensuring that {readable(b)} is not on an exclusive branch which could lead to violations in some traces')
                ancestors_a, ancestors_b, shared = get_shared_ancestors(tree, a_ele, b_ele)
                lca = shared[0]
                lca_idx = ancestors_b.index(lca)
                b_below_lca = ancestors_b[:lca_idx]  # strictly between b and LCA
                if any(elem.tag.endswith("choose") for elem in b_below_lca):
                    logger.info(f'Activity "{readable(b)}" was found before "{readable(a)}", but it is in a different exclusive branch, so precedence cannot be guaranteed in every trace')
                    return False
                logger.info(f'Activity "{readable(b)}" was found before "{readable(a)}", and "{readable(b)}" is not on an exclusive branch relative to LCA, so precedence is True')
                return True
        else:
            logger.add_missing_activity(b)
            logger.info(f'Activity "{readable(a)}" was found but Activity "{readable(b)}" was not found, so precedence "{readable(a)}" requires "{readable(b)}" before it is false')
            return False
    else:
        logger.add_missing_activity(a)
        logger.info(f'Precedence is satisfied vacuously because activity "{readable(a)}" is absent.')
        return True
## Leads To Absence: if activity a exists, activity b does not exist after:
def leads_to_absence(tree, a, b):
    apath = exists(tree, a, log_missing=False)
    bpath = exists(tree, b, log_missing=False)
    if apath is not None:
        if bpath is None:
            logger.info(f'Activity "{readable(b)}" is absent from the process.')
            return True
        else:
            compare = compare_ele(tree, apath, bpath)
            if compare == 0:
                logger.info(f'Activity "{readable(b)}" cannot occur after activity "{readable(a)}" in the identified relationship.')
                return True
            elif compare == -1:
                logger.info(f'Activity "{readable(b)}" can occur after activity "{readable(a)}", violating the absence requirement.')
                return False
            elif compare == 1:
                logger.info(f'Activity "{readable(b)}" can occur after activity "{readable(a)}", violating the absence requirement.')
                return False
            elif compare == 2:
                logger.info(f'Activity "{readable(b)}" cannot occur after activity "{readable(a)}" in the identified relationship.')
                return True
    else:
        logger.info(f'The absence relationship is satisfied vacuously because activity "{readable(a)}" is absent.')
        return True
## Precdence Absence: if activity a exists, then activity b does not exist before
def precedence_absence(tree, a, b):
    apath = exists(tree, a, log_missing=False)
    bpath = exists(tree, b, log_missing=False)
    if apath is not None:
        if bpath is None:
            logger.info(f'Activity "{readable(b)}" is absent from the process.')
            return True
        else:
            compare = compare_ele(tree, apath, bpath)
            if compare == 0: ## exclusive, different branch
                logger.info(f'Activity "{readable(b)}" cannot occur before activity "{readable(a)}" in the identified relationship.')
                return True
            elif compare == -1: ## parallel, different branch
                logger.info(f'Activity "{readable(b)}" can occur before activity "{readable(a)}", violating the absence requirement.')
                return False
            elif compare == 1: ## apath is first
                logger.info(f'Activity "{readable(b)}" cannot occur before activity "{readable(a)}" in the identified relationship.')
                return True
            elif compare == 2: ## bpath is first
                logger.info(f'Activity "{readable(b)}" can occur before activity "{readable(a)}", violating the absence requirement.')
                return False
    else:
        logger.info(f'The absence relationship is satisfied vacuously because activity "{readable(a)}" is absent.')
        return True
## parallel: checks if activities a and b are in parallel, if either does not exist return false
def parallel(tree, a, b):
    if a is None or b is None:
        return False
    apath = exists(tree, a, log_missing=False)
    bpath = exists(tree, b, log_missing=False)
    if apath is not None:
        if bpath is not None:
            compare = compare_ele(tree, apath, bpath)
            if compare == -1:
                logger.info(f'Activities "{readable(a)}" and "{readable(b)}" are in parallel')
                return True
            else:
                logger.info(f'Activities "{readable(a)}" and "{readable(b)}" are not in parallel')
                return False
        else:
            logger.add_missing_activity(b)
            logger.info(f'Activity "{readable(b)}" is missing from the process.')
            return False
    else:
        logger.add_missing_activity(a)
        logger.info(f'Activity "{readable(a)}" is missing from the process.')
        return False
# Resource
## Returns whichever activity is executed a resource, if none does return value is None
def executed_by_identify(tree, resource):
    for call in tree.findall(".//ns0:call", namespace):
        target = call.find('.//ns0:annotations/ns0:_generic/ns0:Resource', namespace)
        if target is not None:
            if target.text is not None:
                resources_split = target.text.split(",")
                for target_resource in resources_split:
                    if resource.strip() == target_resource.strip():
                        label = call.findtext('.//ns0:parameters/ns0:label', default="", namespaces=namespace)
                        if not label:
                            continue
                        logger.info(f'Activity "{label}" was found which is executed by resource {resource}')
                        return label
    logger.info(f'No Activity was found where resource "{resource}" is annotated as Resource')
    return None
## Executed By Annotation: checks if an activity a exists, and if it does if it is executed by resource, by checking the annotation for Input Name: Resource
def executed_by(tree, a, resource,):
    if a is None or resource is None:
        return False
    apath = exists(tree, a, log_missing=False)
    if apath is not None:
        resources = executed_by_annotated(apath, tree)
        for a_resource in resources if resources is not None else []:
            if a_resource.strip() == resource.strip():
                logger.info(f'Activity "{readable(a)}" is executed by Resource "{resource}"')
                return True
        logger.info(f'Activity "{readable(a)}" is not annotated with resource "{resource}".')
        return False
    else:
        logger.add_missing_activity(a)
        logger.info(f'Activity "{readable(a)}" is missing from the process.')
        return False
## Returns the FIRST resource that is executing activity a, used to compare resources for segregation type requirements
def executed_by_return(tree, a):
    if a is None:
        return None
    apath = exists(tree, a, log_missing=False)
    if apath is not None:
        resources = executed_by_annotated(apath, tree)
        for resource in resources if resources is not None else []:
            if not resource or not resource.strip():
                continue
            resource = resource.strip()
            logger.info(f'Activity "{readable(a)}" is executed by resource "{resource}"')
            return resource
        logger.info(f'Activity "{readable(a)}" has no resource annotation.')
        return None
    else:
        logger.add_missing_activity(a)
        logger.info(f'Activity "{readable(a)}" is missing from the process.')
        return None
## Time
# Recurring: checks if an activity is in a loop that contains a timeout activity with time t after a
def recurring(tree, a, t):
    a_ele = exists(tree, a, log_missing=False)
    if a_ele is not None:
        loop_ele = loop(tree, a)
        if loop_ele is not None:
            for timeout in timeouts_exists(loop_ele):
                if timeout[1] is not None:
                    if not timeout[1].isdigit():
                        logger.warning('timeout in the loop uses a dataobject timestamp or is not passed a digit, correct dataobject is assumed, but this is a dynamic data requirement')
                        return leads_to(loop_ele, a_ele, timeout[0])
                    else:
                        logger.debug(f'Identified a timeout in a loop with "{readable(a)}"')
                        if t == int(timeout[1]):
                            logger.debug(f'Verifying existence of "{readable(a)}" in {loop_ele}')
                            return leads_to(loop_ele, a_ele, timeout[0])
            logger.info('No timeout was found to enforce the recurring requirement')
            return False
        else:
            logger.info(f'Activity "{readable(a)}" is not in a loop.')
            return False
    else:
        logger.info(f'Activity "{readable(a)}" is missing from the process, so the recurring requirement is trivially false')
        return False
# timed_alternative: checks if two activities are in a cancel branch relationship, with a timeout before the time_alternative b, if either is missing its false
def timed_alternative(tree, a, b, time):
    a_ele = exists(tree, a, log_missing=False)
    if a_ele is not None:
        b_ele = exists(tree, b, log_missing=False)
        if b_ele is not None:
            for timeout in timeouts_exists(tree):
                  parallel = cancel_first(tree, timeout[0], a_ele)
                  if parallel is not None:
                      if timeout[1] is not None:
                          if not timeout[1].isdigit():
                              logger.warning('timeout in the parallel cancel uses a dataobject timestamp or is not passed a digit, correct dataobject is assumed, but this is a dynamic data requirement')
                              return exists(timeout[0], a)
                          else:
                              logger.debug(f'Identified a timeout in a parallel cancel with "{readable(b)}"')
                              if time == int(timeout[1]):
                                  logger.debug(f'Verifying existence of "{readable(a)}" in {readable(parallel)}')
                                  return exists(parallel, a)
                              else:
                                  logger.info(f'timeout: "{timeout[1]}", while time required is: "{time}"')
                                  return False
            logger.info('No timeout was found to enforce the timed_alternative requirement')
            return False
        else:
            logger.info(f'Activity "{readable(b)}" is missing from the process, so the timed alternative requirement cannot be satisfied.')
            return False
    else:
        logger.info(f'Activity "{readable(a)}" is missing from the process, so the timed alternative requirement cannot be satisfied.')
        return False
## Min Time between two activities, enforced via Voting
def min_time_between(tree, a, b, time, c = None):
    a_sync = False
    if leads_to(tree, a, b):
        apath = exists(tree, a)
        bpath = exists(tree, b)
        ## Original Method had errors, but this pattern never appears in practice, so fix this later
        return True
    else:
        logger.info(f'Activities "{readable(a)}" and "{readable(b)}" are not in a leads_to relationship, so the min_time_between requirement is False')
        return False
## By Due Date: annotated,
## This simply reads the annotation whether the due date is set correctly in the annotation, it does not check actual implementation, could be extended with voting later then it would even work during execution
def by_due_date_annotated(tree, a, timestamp):
    for call in tree.findall(".//ns0:call", namespace):
        label = call.find("ns0:parameters/ns0:label", namespace)
        if label is not None and label.text == a:
            annotation = call.find('.//ns0:annotations/ns0:_generic/ns0:DueDate', namespace)
            if annotation is not None:
                try:
                    due_time = int(annotation.text)
                    required_time = int(timestamp)
                except (TypeError, ValueError):
                    logger.info(f'Activity "{readable(a)}" has an invalid or missing due date timestamp.')
                    return False
                if due_time <= required_time:
                    logger.info(f'Annotation for Activity "{readable(a)}" which equals the timestamp or is smaller was found')
                    return True
                else:
                    logger.info(f'Activity "{readable(a)}" has an annotated due date later than the required deadline')
                    return False
            else:
                logger.info(f'Activity "{readable(a)}" does not have a annotation for a due date, add it using the generic annotations DueDate with a unix timestamp')
                return False
    logger.add_missing_activity(a)
    logger.info(f'Activity "{a}" does not exist in the tree, and can accordingly never be executed before its due date')
    return False
## By Due Date: checks if the due date requirement is explicitly defined through sync check
def by_due_date_explicit(tree, a, timestamp):
    apath = exists(tree, a, log_missing=False)
    if apath is not None:
        for call in due_date_exists(tree):
            if not call[2]:
                continue
            try:
                due_time = int(call[1])
                required_time = int(timestamp)
            except (TypeError, ValueError):
                logger.debug("Skipping an invalid or missing due date timestamp.")
                continue
            if due_time <= required_time:
                condition = f"data.{call[2]}"
                logger.debug(f'found a due date activity that enforces the date requirement, check for alternative branch with condition: "{readable(condition)}" that eventually leads to "{readable(a)}"')
                return condition_directly_follows(tree, condition, a)
        logger.info(f'no due date activity was found to enforce the due date requirement')
        return False
    else:
        logger.add_missing_activity(a)
        logger.info(f'Activity "{readable(a)}" does not exist in the tree, and can accordingly never be executed before its due date')
        return False
## checks both annotated and explicit, returns true if either
def by_due_date(tree, a, timestamp, c = None):
    annotated = by_due_date_annotated(tree, a, timestamp)
    explicit = by_due_date_explicit(tree, a, timestamp)
    logger.info(f'The due date is enforced through annotation: {annotated}. The due date is enforced explicitly: {explicit}. Overall this means the due date is {annotated or explicit}')
    if explicit:
        return True
    elif annotated:
        logger.warning('Assurance level is reduced, since the due date is only enforced through annotation')
        return True
    else:
        return False
## There are technically many ways to implement this and accordingly many ways this could be checked, we enforcce here a very visually pleasing way of enforcing this, which is a event based gateway with a timeout. If said timeout finishes first it would mean that the max time between has passed. This is just one of many ways such as adding syncs before and after a and b, but this would be much less checkable and also have several ways of implementing
def max_time_between(tree, a, b, time, c = None):
    if a is None or b is None:
        return False
    apath = exists(tree, a, log_missing=False)
    bpath = exists(tree, b, log_missing=False)
    if apath is not None:
        if bpath is not None:
            for timeout in timeouts_exists(tree):
                if cancel_last(tree, timeout[0], bpath) is not None:
                    if timeout[1] is not None:
                        if not timeout[1].isdigit():
                            logger.warning('timeout in the parallel with cancel uses a dataobject timestamp or is not passed a digit')
                            return True
                        else:
                            logger.debug(f'Identified a timeout in a parallel with cancel relationship with "{readable(b)}"')
                            if time != int(timeout[1]):
                                logger.info(f'Timeout is {timeout[1]} seconds, but {time} seconds are required.')
                                return False
                            return True## only works as long as all times are parsed as seconds
                    else:
                        logger.info('timeout in the parallel with cancel is not passed a argument or 0')
                        return False
                    ## A timeout is in an event based gateway with the second one, can be explicitly checked
            logger.info('No timeout was found to enforce the max time between requirement')
            return False
        else:
            logger.add_missing_activity(b)
            logger.info(f'Activity "{readable(b)}" is missing from the process.')
            return False
    else:
        logger.add_missing_activity(a)
        logger.info(f'Activity "{readable(a)}" is missing from the process.')
        return False
## Data
## Send Exist: Checks if any activity in tree sends data data, returns those activity as a list or None
def send_exist(tree, data, complete = False):
    if data.startswith("data."):
        data = data.split(".", 1)[1]
    dataobjects = data_objects(tree)
    returnlist = []
    for call in dataobjects:
        for data_object in call[1]:
            if data_object == data:
                label = call[0].find("ns0:parameters/ns0:label", namespace)
                if label is not None:
                    label = label.text
                logger.info(f'Activity "{label}" sends data object "{data}".')
                returnlist.append(call[0])
    if len(returnlist) > 0:
        if complete:
            return returnlist
        else:
            return returnlist[0]
    else:
        logger.info(f'No activity sends data object "{data}".')
        return None
## Receive Exist: Checks if any activity in tree receives data data, returns those activities or None
def receive_exist(tree, data, complete = False):
    if data.startswith("data."):
        data = data.split(".", 1)[1]
    dataobjects = data_objects(tree)
    returnlist = []
    for call in dataobjects:
        for data_object in call[2]:
            if data_object == data:
                label = call[0].find("ns0:parameters/ns0:label", namespace)
                if label is not None:
                    label = label.text
                logger.info(f'Activity "{label}" receives data object "{data}".')
                returnlist.append(call[0])
    if len(returnlist) > 0:
        if complete:
            return returnlist
        else:
            return returnlist[0]
    else:
        logger.info(f'No activity receives data object "{data}".')
        return None
def activity_sends(tree, a, data):
    if a is None:
        return True
    if data.startswith("data."):
        data = data.split(".", 1)[1]
    apath = exists(tree, a, log_missing=False)
    if apath is not None:
        a_dict = activity_data_checks(tree, apath)
        arguments = a_dict["arguments"]
        prepare = a_dict["prepare"]
        for occurance in arguments:
            if occurance == data:
                logger.info(f'data object "{data}" is sent in the arguments of activity "{readable(a)}"')
                return True
        for occurance in prepare:
            if occurance == data:
                logger.info(f'data object "{data}" is prepared for sending in prepare of activity "{readable(a)}"')
                return True
        logger.info(f'Data object "{data}" is not sent by activity "{readable(a)}".')
        return False
    else:
        logger.info(f'Data sending is satisfied vacuously because activity "{readable(a)}" is absent.')
        return True
def activity_receives(tree, a, data):
    if a is None:
        return True
    apath = exists(tree, a, log_missing=False)
    if data.startswith("data."):
        data = data.split(".", 1)[1]
    if apath is not None:
        a_dict = activity_data_checks(tree, apath)
        finalize = a_dict["finalize"]
        for occurance in finalize:
            if occurance == data:
                logger.info(f'data object "{data}" is finalized from Activity "{readable(a)}"')
                return True
        logger.info(f'Data object "{data}" is not received in the finalize section of activity "{readable(a)}".')
        return False
    else:
        logger.add_missing_activity(a)
        logger.info(f'Data reception is satisfied vacuously because activity "{readable(a)}" is absent.')
        return True
def condition(tree, condition):
    if condition_finder(tree, condition) is not None:
        logger.info(f'Branch with condition {condition!r} exists.')
        return True
    logger.info(f"No branch with condition {condition!r} was found.")
    return False
## One aspect to note, is that this function works trivially with terminates, because there can always only be a single terminate per branch
def condition_directly_follows(tree, condition, a):
    impacts = list(condition_impacts(tree, condition))
    parent_map = {c: p for p in tree.iter() for c in p}
    if len(impacts) > 1:
        i = 0
        while i < len(impacts) - 1:
            if directly_follows(tree, impacts[i], impacts[i + 1]):
                impacts.pop(i)
            else:
                i += 1
        logger.debug(f'Found {len(impacts)} calls that influence condition "{condition}"')
    if len(impacts) < 2:
        branch = condition_finder(tree, condition)
        if branch is None:
            logger.info(f'No branch with condition \'{condition}\' was found.')
            return False
        apath = exists(branch, a, log_missing=False)
        if apath is None:
            logger.info(f'Activity "{readable(a)}" is missing from the branch following condition \'{condition}\'.')
            return False
        elements = [
            elem for elem in branch.iter()
            if elem.tag.endswith("call") or elem.tag.endswith("terminate")
        ]
        if not elements or elements[0] != apath:
            logger.info(f'Activity "{readable(a)}" is not the first activity in the branch following condition \'{condition}\'.')
            return False
        if len(impacts) == 0:
            predecessor = exists(tree, "Start Activity", log_missing=False)
        else:
            predecessor = impacts[0]
        if predecessor is None or branch not in parent_map:
            logger.info(f'The required predecessor of the branch with condition \'{condition}\' could not be identified.')
            return False
        print("Predecessor ID:", predecessor.get("id"))
        print("Siblings:",
              [(elem.tag.split("}")[-1], elem.get("id"), readable(elem)) for elem in parent_map[predecessor]])
        if not siblings(predecessor, parent_map[branch], parent_map):
            logger.info(f'The branch with condition \'{condition}\' does not directly follow "{readable(predecessor)}".')
            return False
        logger.info(f'Activity "{readable(a)}" directly follows condition \'{condition}\'.')
        return True
    branches = multi_condition_finder(tree, condition)
    if len(branches) == 0:
        logger.info(f'No branch with condition \'{condition}\' was found.')
        return False
    if len(impacts) != len(branches):
        logger.warning(f'Condition \'{condition}\' does not have a corresponding branch for every activity that can change its value.')
        return False
    for i, (impact, branch) in enumerate(zip(impacts, branches)):
        logger.debug(f'Checking data impact and branch pair {i + 1}')
        apath = exists(branch, a, log_missing=False)
        if apath is None:
            logger.info(f'Activity "{readable(a)}" is missing from the branch following condition \'{condition}\' after "{readable(impact)}".')
            return False
        elements = [
            elem for elem in branch.iter()
            if elem.tag.endswith("call") or elem.tag.endswith("terminate")
        ]
        if not elements or elements[0] != apath:
            logger.info(f'Activity "{readable(a)}" is not the first activity in the branch following condition \'{condition}\' after "{readable(impact)}".')
            return False
        if branch not in parent_map:
            logger.info(f'The parent of the branch with condition \'{condition}\' could not be identified.')
            return False
        if not siblings(impact, parent_map[branch], parent_map):
            logger.info(f'The branch with condition \'{condition}\' does not directly follow "{readable(impact)}".')
            return False
    logger.info(f'Activity "{readable(a)}" directly follows condition \'{condition}\' in all identified branches.')
    return True
## activity failure eventually follows: If an activity a fails then b has to be executed. Checks for existence of a and b and then checks if a has a dataobject rescue that then has to exist in a condition towards a branch b
def failure_eventually_follows(tree, a, b):
    apath = exists(tree, a, log_missing=False)
    bpath = exists(tree, b, log_missing=False)
    if apath is not None:
        if bpath is not None:
            dataobjects = activity_data_checks(tree,apath)
            for data_object in dataobjects["rescue"]:
                condition = f"data.{data_object}"
                logger.debug(f'Found a data object "{data_object}" that is used in a rescue of "{readable(a)}", checking if there is a branch with condition: "{condition}" that eventually leads to "{readable(b)}"')
                if condition_eventually_follows(tree, condition, b):
                    logger.info(f'Activity "{readable(b)}" eventually follows the failure of "{readable(a)}" through the data object "{data_object}"')
                    return True
            logger.info(f'No data object in rescue of "{readable(a)}" is used in a branch condition, so failure eventually follows cannot be guaranteed')
            return False
        else:
            logger.add_missing_activity(b)
            logger.info(f'Activity "{readable(b)}" is missing from the process, so failure eventually follows cannot be guaranteed')
            return False
    else:
        logger.add_missing_activity(a)
        logger.info(f'Activity "{readable(a)}" is missing from the process, so failure eventually follows is trivially true')
        return True
## activity failure directly follows: If an activity a fails then b has to be executed directly after. Checks for existence of a and b and then checks if a has a dataobject rescue that then has to exist in a condition towards a branch b that directly follows
def failure_directly_follows(tree, a, b):
    apath = exists(tree, a, log_missing=False)
    bpath = exists(tree, b, log_missing=False)
    if apath is not None:
        if bpath is not None:
            dataobjects = activity_data_checks(tree, apath)
            for data_object in dataobjects["rescue"]:
                condition = f"data.{data_object}"
                logger.debug(f'Found a data object "{data_object}" that is used in a rescue of "{readable(a)}", checking if there is a branch with condition: "{condition}" that directly leads to "{readable(b)}"')
                if condition_directly_follows(tree, condition, b):
                    logger.info(f'Activity "{readable(b)}" directly follows the failure of "{readable(a)}" through the data object "{data_object}"')
                    return True
            logger.info(f'No data object in rescue of "{readable(a)}" is used in a branch condition, so failure directly follows cannot be guaranteed')
            return False
        else:
            logger.add_missing_activity(b)
            logger.info(f'Activity "{readable(b)}" is missing from the process, so failure directly follows cannot be guaranteed')
            return False
    else:
        logger.add_missing_activity(a)
        logger.info(f'Activity "{readable(a)}" is missing from the process, so failure directly follows is trivially true')
        return True
## Eventually follows a data condition. The default here is to check in the same branch (see scope = "branch") if the scope is said to global it checks anywhere after the branch as well
def condition_eventually_follows(tree, condition, a, scope = "branch"):
    branch = condition_finder(tree, condition)
    if branch is not None:
        apath = exists(branch,a, log_missing=False)
        if apath is not None:
            logger.debug(f'Activity "{readable(a)}" was found on branch following condition "{condition}"')
            impacts = condition_impacts(tree, condition)
            logger.debug(f'Found {len(impacts)} calls that influence condition "{condition}". Checking if all are prior to the branch')
            for call in impacts:
                if not leads_to_soft(tree, call, branch):
                    logger.warning(f"Found a call {readable(call)} that is not prior to the identified branch, so compliance can be violated if said call can cause the condition to evaluate to true")
                    return False
            logger.info(f"All calls that influence the condition are prior to the condition, so eventually follows is satisfied")
            return True
        else:
            if scope == "branch":
                logger.info(f'Activity "{readable(a)}" is missing from the branch following condition {condition!r}.')
                return False
            else: ## Scope is global or misspelled
                logger.debug(f'Branch following condition "{condition}" was found, however the Activity "{readable(a)}" was not found on the branch, since the scope is global, the two elements are compared')
                apath = exists(tree, a, log_missing=False)
                if apath is not None:
                    compare = compare_ele(tree, branch, apath)
                    if compare == 0: ## ele and branch are exclusive different branches
                        logger.info(f'branch and "{readable(a)}" are on different exclusive branches')
                        return False
                    elif compare == -1:
                        logger.info(f'branch and "{readable(a)}" are on different parallel branches')
                        return False
                    elif compare == 1:
                        logger.info(f'branch is before "{readable(a)}", True')
                        return True
                    elif compare == 2:
                        logger.info(f'branch is after "{readable(a)}", False')
                        return False
                else:
                    logger.info(f'Activity "{readable(a)}" does not exist in the process, eventually follows is False')
                    return False
    else:
        logger.info(f'No branch with condition: "{condition}" was found')
        return False
def data_leads_to_absence(tree, condition, a):
    return not condition_eventually_follows(tree, condition, a)
## Obligations vs Permissions: These can be modeled on the requirements side, using ands, ors and by just included the rule or not
## Complex resource requirements: These can also be modeled on the requirements side usind ands, ors and by just including rule or not
