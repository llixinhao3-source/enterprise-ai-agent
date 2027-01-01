# Run with bash. Only populate a new folder.
set -eu
root="${1:?supply a new destination directory}"
mkdir "$root"
mkdir "$root/assets"
fetch_lab() {
    git init -q "$root/$1"
    git -C "$root/$1" fetch -q --depth=1 "https://github.com/llixinhao3-source/$1.git" "$2"
    git -C "$root/$1" checkout -q --detach "$2"
}
fetch_lab enterprise-rag-eval 93aeb654c912b1446c4c36694f4b580a0cbb5e3c
fetch_lab jewelry-ai-retouch 8be3152da596e9427ffd8eb258dd2d8a3769395c
fetch_lab ai-video-studio 23ff0fec2bec6dc9a10ef1b89500bc5176726aa7
curl -fsSL --retry 3 https://raw.githubusercontent.com/scikit-image/scikit-image/v0.22.0/skimage/data/coffee.png -o "$root/assets/coffee.png"
python -c 'from pathlib import Path;import hashlib,sys;sys.exit(hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest()!="cc02f8ca188b167c775a7101b5d767d1e71792cf762c33d6fa15a4599b5a8de7")' "$root/assets/coffee.png"
curl -fsSL --retry 3 https://raw.githubusercontent.com/scikit-image/scikit-image/v0.22.0/skimage/data/clock_motion.png -o "$root/assets/clock.png"
python -c 'from pathlib import Path;import hashlib,sys;sys.exit(hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest()!="f029226b28b642e80113d86622e9b215ee067a0966feaf5e60604a1e05733955")' "$root/assets/clock.png"
