#!/usr/bin/python
import os
import yaml
from ansible.module_utils.basic import AnsibleModule
from ansible_collections.os_migrate.os_migrate.plugins.module_utils import serialization

#DOCUMENTATION = r"""
#---
#module: ensure_resources_file
#short_description: Initialize a missing OS-Migrate resource file
#version_added: "1.1.0"
#description:
#  - Run after export has succeeded, including an empty export loop.
#  - Existing files are never overwritten.
#options:
#  path:
#    description: Resource file path in an existing export directory.
#    type: path
#    required: true
#author:
#  - Seamless migration operators
#"""
#EXAMPLES = r"""
#- name: Ensure routers export exists
#  os_migrate.os_migrate.ensure_resources_file:
#    path: "{{ os_migrate_data_dir }}/routers.yml"
#"""
#RETURN = r"""
#path:
#  description: Resource file path.
#  type: str
#  returned: always
#"""


def ensure_file(file_path, check_mode=False):
    if os.path.lexists(file_path):
        if os.path.islink(file_path) or not os.path.isfile(file_path):
            raise ValueError("Resource path is not a regular file: " + file_path)
        return False
    if check_mode:
        return True
    payload = yaml.safe_dump(serialization.new_resources_file_struct(), sort_keys=False)
    try:
        fd = os.open(file_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(payload)
    return True


def main():
    module = AnsibleModule(
        argument_spec={"path": {"type": "path", "required": True}},
        supports_check_mode=True,
    )
    file_path = module.params["path"]
    try:
        changed = ensure_file(file_path, module.check_mode)
    except (OSError, ValueError) as error:
        module.fail_json(msg=str(error), path=file_path)
    module.exit_json(changed=changed, path=file_path)


if __name__ == "__main__":
    main()
