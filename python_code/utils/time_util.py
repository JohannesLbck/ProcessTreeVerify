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
import xml.etree.ElementTree as ET
import logging
from hashmap import HashTable
from datetime import datetime, timezone
from dateutil.parser import parse
from utils.data_util import parse_data_access
logger = logging.getLogger(__name__)
## time exists returns a list of all timeouts with their timeout fields
def timeouts_exists(root):
    namespace = {"ns0": "http://cpee.org/ns/description/1.0"}
    results = []
    # Iterate through all <call> elements
    for call in root.findall(".//ns0:call[@endpoint='timeout']", namespace):
        timeout_element = call.find(".//ns0:arguments/ns0:timeout", namespace)
        if timeout_element is not None:
            timeout_value = timeout_element.text.strip() if timeout_element.text else None
            results.append((timeout_element, timeout_value))
    return results
def parse_timestamp(txt):
    if txt is None or not txt.strip():
        return None
    txt = txt.strip()
    if txt.startswith("data."):
        logger.warning(f'Timestamp "{txt}" references a dynamic data object, reducing verification assurance.')
        return txt[5:].strip()
    try:
        if txt.lstrip("-").isdigit():
            return datetime.fromtimestamp(int(txt), timezone.utc).replace(tzinfo=None).isoformat()
        return parse(txt).isoformat()
    except (ValueError, OverflowError, OSError):
        logger.error(f'Timestamp "{txt}" could not be parsed.')
        return None
## wait until exists: returns a list of all wait_untils with their timestamp fields
## if timestamp field = string: label of a dataobject
## if timestamp is a datatime: it is the passed timestamp
def wait_until_exists(root):
    namespace = {"ns0": "http://cpee.org/ns/description/1.0"}
    results = []
    # Iterate through all <call> elements
    for call in root.findall(".//ns0:call[@endpoint='wait_until']", namespace):
        timeout_element = call.find(".//ns0:arguments/ns0:timestamp", namespace)
        if timeout_element is not None:
            timeout_value = timeout_element.text.strip() if timeout_element.text else None
            return_value = parse_timestamp(timeout_value)
            results.append((timeout_element, return_value))
    return results
## sync exists: returns a list of all sync elements with the data_object that its written in
## if no syncs: empty list
## if not written into any data_object, data_object is None
def sync_exists(root):
    namespace = {"ns0": "http://cpee.org/ns/description/1.0"}
    results = []
    # Iterate through all <call> elements
    for call in root.findall(".//ns0:call[@endpoint='sync']", namespace):
        finalize = call.find(".//ns0:finalize", namespace)
        data_object = None
        if finalize is not None and finalize.text:
            assignments = parse_data_access(finalize.text.strip())
            ## checking if data_object is assigned correctly
            for key, value in assignments.items():
                if value.strip() in {"result['Time']", 'result["Time"]'}:
                    data_object = key
                    break
            if data_object is None:
                logger.info('The sync result is not correctly assigned to a data object.')
        results.append((call, data_object))
    return results
def due_date_exists(root):
    namespace = {"ns0": "http://cpee.org/ns/description/1.0"}
    results = []
    # Iterate through all <call> elements
    for call in root.findall(".//ns0:call[@endpoint='due_date']", namespace):
        timestamp_element = call.find(".//ns0:arguments/ns0:timestamp", namespace)
        finalize = call.find(".//ns0:finalize", namespace)
        due_time = None
        data_object = None
        if timestamp_element is not None and timestamp_element.text:
            due_time = timestamp_element.text.strip()
        if finalize is not None and finalize.text:
            assignments = parse_data_access(finalize.text.strip())
            ## checking if data_object is assigned correctly
            for key, value in assignments.items():
                if "result['result']" in value or 'result["result"]' in value:
                    data_object = key
                    break
            if data_object is None:
                logger.info('The due date result is not correctly assigned to a data object.')
        results.append((call, due_time, data_object))
    return results