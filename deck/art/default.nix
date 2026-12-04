# The three watch wallpapers, drawn as SVG and rendered to 1920x1080 PNGs.
# Jarvis may paint its own versions into the paint locker; these are the
# defaults it falls back to.
{
  runCommand,
  resvg,
  cormorant,
  literata,
  dm-mono,
}:
runCommand "station-wallpapers"
  {
    nativeBuildInputs = [ resvg ];
  }
  ''
    mkdir -p $out
    for w in day evening night; do
      resvg --skip-system-fonts \
        --use-fonts-dir ${cormorant}/share/fonts \
        --use-fonts-dir ${literata}/share/fonts \
        --use-fonts-dir ${dm-mono}/share/fonts \
        --width 1920 --height 1080 \
        ${./.}/$w.svg $out/$w.png
    done
  ''
