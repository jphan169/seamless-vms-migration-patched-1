from ansible.module_utils.basic import AnsibleModule
from ansible_collections.os_migrate.os_migrate.plugins.module_utils import os_auth


def _owner(group):
    return group.get("project_id") or group.get("tenant_id")


def ensure_security_group(conn, name, check_mode=False):
    project_id = conn.current_project_id
    if not project_id:
        raise ValueError("Conversion host requires a project-scoped credential")
    if not name or not name.strip():
        raise ValueError("Conversion security group name must not be empty")

    # Never find_security_group(name): an admin may see another project's group.
    matches = [
        group for group in conn.network.security_groups(name=name, project_id=project_id)
        if group.get("name") == name and _owner(group) == project_id
    ]
    if len(matches) > 1:
        raise ValueError(
            "Multiple security groups named %s in project %s; resolve duplicates first"
            % (name, project_id)
        )
    changed = not matches
    if changed and check_mode:
        return {"changed": True, "project_id": project_id, "security_group_id": None}
    if matches:
        group_id = matches[0].get("id")
    else:
        group = conn.network.create_security_group(
            name=name,
            project_id=project_id,
            description="OS-Migrate conversion host security group",
        )
        group_id = group.get("id")
    if not group_id:
        raise ValueError("Neutron returned a security group without an ID")

    # Re-read by ID before any rule or server operation.
    group = conn.network.get_security_group(group_id)
    if _owner(group) != project_id or group.get("name") != name:
        raise ValueError(
            "Refusing security group %s: expected name %s in project %s, got project %s"
            % (group_id, name, project_id, _owner(group))
        )
    return {"changed": changed, "project_id": project_id, "security_group_id": group_id}


def main():
    module = AnsibleModule(
        argument_spec=os_auth.openstack_full_argument_spec(
            name={"type": "str", "required": True}
        ),
        supports_check_mode=True,
    )
    conn = os_auth.get_connection(module)
    try:
        result = ensure_security_group(conn, module.params["name"], module.check_mode)
    except Exception as error:
        module.fail_json(msg=str(error))
    module.exit_json(**result)


if __name__ == "__main__":
    main()
