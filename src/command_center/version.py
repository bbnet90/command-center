from importlib import metadata

FALLBACK = "0.4.0"


def version():
    try:
        return metadata.version("command-center")
    except metadata.PackageNotFoundError:
        return FALLBACK
