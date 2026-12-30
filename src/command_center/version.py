from importlib import metadata

FALLBACK = "0.4.3"


def version():
    try:
        return metadata.version("command-center")
    except metadata.PackageNotFoundError:
        return FALLBACK
