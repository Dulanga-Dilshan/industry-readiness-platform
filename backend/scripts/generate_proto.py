"""Generate gRPC stubs from src/proto/*.proto into src/proto/.

Run from backend/:  uv run python scripts/generate_proto.py
Uses `-I src` so generated imports read `from proto import jobs_pb2` (plan section 3.4).
"""

import sys
from importlib.resources import files
from pathlib import Path

from grpc_tools import protoc

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"


def main() -> int:
    protos = sorted((SRC / "proto").glob("*.proto"))
    if not protos:
        print("No .proto files in src/proto/. Copy jobs.proto and advisor.proto there first.")
        return 1
    well_known = files("grpc_tools") / "_proto"  # google/protobuf/*.proto bundled with grpcio-tools
    args = ["protoc", f"-I{SRC}", f"-I{well_known}", f"--python_out={SRC}", f"--grpc_python_out={SRC}"]
    args += [str(p) for p in protos]
    return protoc.main(args)


if __name__ == "__main__":
    sys.exit(main())
