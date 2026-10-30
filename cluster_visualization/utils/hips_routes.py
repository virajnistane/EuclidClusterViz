"""Static Flask routes that serve local HiPS tile trees to Aladin Lite."""

import os

from flask import send_from_directory
from loguru import logger

# URL name -> Config attribute holding the HiPS directory
HIPS_ROUTES = (("mask", "mask_hips_path"), ("rgb", "color_hips_path"))


def hips_url(config, name):
    """URL prefix of a configured HiPS (e.g. /hips/rgb), or None when its directory is missing."""
    path = getattr(config, dict(HIPS_ROUTES)[name], None) if config else None
    return f"/hips/{name}" if path and os.path.isdir(path) else None


def register_hips_routes(server, config):
    """Serve each configured HiPS directory at /hips/<name>/<path>."""
    for name, attr in HIPS_ROUTES:
        url = hips_url(config, name)
        if url is None:
            path = getattr(config, attr, None) if config else None
            if path:
                logger.warning(f"HiPS {name}: directory not found, not served: {path}")
            continue
        hips_dir = os.path.abspath(getattr(config, attr))
        server.add_url_rule(
            f"{url}/<path:filename>",
            endpoint=f"serve_hips_{name}",
            view_func=lambda filename, _dir=hips_dir: send_from_directory(_dir, filename),
        )
        logger.info(f"HiPS {name} tiles served at {url}/ from {hips_dir}")
