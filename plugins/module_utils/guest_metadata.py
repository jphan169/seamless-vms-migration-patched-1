from ansible_collections.os_migrate.os_migrate.plugins.module_utils import exc


KEYS = ("os_type", "hw_qemu_guest_agent")


def _get(resource, key, default=None):
    if isinstance(resource, dict):
        return resource.get(key, default)
    return getattr(resource, key, default)


def normalize(metadata):
    metadata = metadata or {}
    missing = [key for key in KEYS if metadata.get(key) is None or metadata.get(key) == ""]
    if missing:
        raise exc.InconsistentState(
            "Missing source boot image properties: %s. Set these on the SOURCE "
            "boot volume/image after confirming the guest configuration, then "
            "re-export workloads with this patch. No OS/QGA value is guessed."
            % ", ".join(missing)
        )
    os_type = str(metadata["os_type"]).strip().lower()
    if os_type not in ("linux", "windows"):
        raise exc.InconsistentState("Unsupported source os_type: %r" % metadata["os_type"])
    qga = str(metadata["hw_qemu_guest_agent"]).strip().lower()
    if qga in ("yes", "true", "1", "on"):
        qga = "yes"
    elif qga in ("no", "false", "0", "off"):
        qga = "no"
    else:
        raise exc.InconsistentState(
            "Invalid source hw_qemu_guest_agent: %r" % metadata["hw_qemu_guest_agent"]
        )
    return {"os_type": os_type, "hw_qemu_guest_agent": qga}


def source_boot_metadata(conn, server, volumes):

    image_id = (_get(server, "image") or {}).get("id")
    metadata = {}
    if not image_id:
        root_device = _get(server, "root_device_name")
        server_id = _get(server, "id")
        matches = [v for v in volumes if root_device and any(
            _get(a, "device") == root_device and _get(a, "server_id") == server_id
            for a in (_get(v, "attachments") or [])
        )]
        if not matches:
            matches = [v for v in volumes if str(
                _get(v, "is_bootable", False)
            ).lower() in ("true", "yes", "1")]
        if len(matches) != 1:
            raise exc.InconsistentState(
                "Cannot uniquely identify source root volume for %s; "
                "check root_device_name and volume attachments/bootable flags." % server_id
            )
        metadata = dict(_get(matches[0], "volume_image_metadata") or {})
        image_id = metadata.get("image_id")

    # Do not depend on a still-existing Glance image when the root volume has both keys.
    if image_id and any(metadata.get(key) in (None, "") for key in KEYS):
        image = conn.image.get_image(image_id)
        properties = _get(image, "properties") or {}
        for key in KEYS:
            if metadata.get(key) in (None, ""):
                value = _get(image, key)
                metadata[key] = properties.get(key) if value is None else value
    return normalize(metadata)


def apply_boot_metadata(conn, sdk_params, source_metadata):
    roots = [m for m in sdk_params.get("block_device_mapping", [])
             if str(m.get("boot_index")) == "0"]
    if len(roots) != 1:
        raise exc.InconsistentState("Expected exactly one destination boot_index=0 mapping")
    root = roots[0]
    if root.get("source_type") != "volume" or root.get("destination_type", "volume") != "volume":
        # A local image boot consumes the mapped destination image properties instead.
        return
    expected = normalize(source_metadata)
    volume_id = root["uuid"]
    volume = conn.block_storage.get_volume(volume_id)
    current = _get(volume, "volume_image_metadata") or {}
    if all(str(current.get(k)).strip().lower() == v for k, v in expected.items()):
        return
    conn.block_storage.set_volume_image_metadata(volume_id, **expected)
    volume = conn.block_storage.get_volume(volume_id)
    actual = _get(volume, "volume_image_metadata") or {}
    if normalize(actual) != expected:
        raise exc.InconsistentState(
            "Destination root volume %s did not retain source OS/QGA properties; "
            "Nova creation aborted." % volume_id
        )
