# A local AI for when the internet's out. Keel.
#
# Ollama runs small open models on the laptop itself (CPU only: the Intel
# graphics wouldn't help much). It listens only on this laptop, and Bosun
# can't reach it: its sandbox only reaches the allowed websites. Models load when
# asked and leave memory after five idle minutes. Javi talks to it through
# the Alpaca app (deck/apps.nix) or `ollama run` in a terminal; models are
# pulled by hand (`ollama pull <name>`), so nothing downloads by itself.
{ ... }:
{
  services.ollama = {
    enable = true;
    environmentVariables = {
      OLLAMA_MAX_LOADED_MODELS = "1"; # 8 GB of RAM: one model at a time
      OLLAMA_KEEP_ALIVE = "5m";
    };
  };

  # If a model is too big for the laptop, Ollama gets stopped, not the desktop.
  systemd.services.ollama.serviceConfig = {
    MemoryHigh = "4G";
    MemoryMax = "5G";
    CPUWeight = 50;
  };
}
