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
fetch_lab enterprise-rag-eval 6270b07d27fa2166c17cc38cb7d3d238dad0129b
fetch_lab jewelry-ai-retouch 80bccc0db7283f1b4afefe2b666820cd78f7942c
fetch_lab ai-video-studio 10760862056bc6e52abdd060fce3d1a370f1436a
curl -fsSL --retry 3 https://raw.githubusercontent.com/scikit-image/scikit-image/v0.22.0/skimage/data/coffee.png -o "$root/assets/coffee.png"
python -c 'from pathlib import Path;import hashlib,sys;sys.exit(hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest()!="cc02f8ca188b167c775a7101b5d767d1e71792cf762c33d6fa15a4599b5a8de7")' "$root/assets/coffee.png"
cp "$(dirname "$0")/business/samples/clock.png" "$root/assets/clock.png"
python -c 'from pathlib import Path;import hashlib,sys;sys.exit(hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest()!="6a2a7fca965fc61e891e446df84c78ceee5651c07955851648de4bac5bd90221")' "$root/assets/clock.png"
