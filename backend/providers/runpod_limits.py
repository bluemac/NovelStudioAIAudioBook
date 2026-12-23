"""Bounds for the documented RunPod queue-worker input contract."""

# /run accepts a 10 MB JSON body. Six MiB leaves room for base64 expansion,
# the workflow and a maximum-length escaped prompt.
MAX_REFERENCE_BYTES = 6 * 1024 * 1024
