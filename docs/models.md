# Models for the station's agents

First written by Claude on 2026-12-05 from public guides and leaderboards.
Bosun keeps it up to date: `docs/` is deck, so propose changes and Javi
merges. Speeds below are the guides' estimates, not measurements on Javi's
PC. Measure before relying on them, and write the real numbers in here.

## The machines

- **Javi's PC does the heavy lifting.** RTX 3060 with 12 GB of video memory,
  16 GB of RAM, Ryzen 5 5600X. It already runs LM Studio (Qwen 3.5 9B),
  ComfyUI (WAI-Illustrious-SDXL, an anime image model), SillyTavern and
  Talemate. Its services are reachable over Tailscale only.
- **The laptop (the station)** has 8 GB of RAM and Intel graphics: no local
  models. It uses the PC's.
- **Bosun can't reach the PC yet.** Its walls block the tailnet on purpose.
  Opening one narrow door (only the PC's model server) is a keel decision
  for Javi.
- **Bosun runs on Javi's Claude plan**, so everything it does counts against
  his usage. Bulk work (drafts, captions, images, video, voice) belongs on
  the PC's local models, which cost nothing per use.

## Language models (12 GB card, 16 GB RAM)

Javi's goal is general intelligence and reasoning, not just coding, and
uncensored ("abliterated": refusals removed) builds are fine. Abliteration
often costs a little intelligence, so compare on the UGI leaderboard
(Hugging Face space `DontPlanToEnd/UGI-Leaderboard`: W/10 is willingness,
NatInt is whether it's still smart) and test before switching.

- **Start here: Gemma 4 12B** (dense). Q4_K_M is about 7-8 GB, so it fits
  entirely on the card with room for context: fast and steady. Look for an
  abliterated build of it.
- **Stronger, at a cost: Qwen3.6-35B-A3B** (MoE: 35B total, 3B active).
  The abliterated build is `huihui_ai/Qwen3.6-abliterated:35b` on Ollama.
  On a 3060 it measured about 39 tokens/s at Q4_K_M (22 GB) and 23 at
  IQ3_XXS (13 GB), with the experts in system RAM (`--n-cpu-moe 24`). Those
  runs had 32 GB of RAM or more; with 16 GB it will swap, so try IQ3_XXS
  and watch memory. 32 GB in the PC is what unlocks this one.
- **Already installed: Qwen 3.5 9B** (about 7 GB). Fine fallback.
- **Strongest reasoning in reach, but not on this card yet: Qwen3.8-27B**
  (dense, Apache 2.0, August 2026; GPQA Diamond 89.2). Its 4-bit build is
  about 17 GB; only a 2-bit build (11-13 GB, less accurate) fits 12 GB.
- **GLM:** even GLM 5.3 Flash, the small version of what Javi uses through
  NanoGPT, is a 320B-parameter MoE (about 180 GB at 4-bit), far beyond the
  PC. Keep using GLM through NanoGPT when a job needs more than the PC can
  give (it costs credits). The small GLM-4.7-Flash (30B MoE, January 2026) is in the same
  weight class as Qwen3.6-35B-A3B and older, so Qwen is the better pick.
- **Not Qwen3.7-Plus:** an earlier version of this page suggested it, but
  it's a large model, not one for a 12 GB card.
- Long agent runs (past about 20 turns) overflow the card at full context:
  summarize and start fresh.

## Images

- SDXL-class models are the comfortable fit for 12 GB. WAI-Illustrious-SDXL
  is already installed for anime.

## Video (ComfyUI)

- **Wan 2.2 TI2V-5B, Q8 GGUF (5.4 GB): the best fit.** About 5-second clips
  at 720p. Expect minutes per clip; no measured 3060 timing published yet.
- **Wan 2.2 A14B, Q4 GGUF:** better quality, slower; relies on RAM
  offloading, and 16 GB of RAM is below the 32 GB guides recommend.
- **LTX-2.5** is the only one with built-in audio, but too big for 12 GB in
  practice.
- Vertical 9:16 isn't covered by the guides; it needs custom sizes. Test it.

## Voice (text to speech)

- **Chatterbox-Turbo** (350M, MIT license, clones a voice from 5-10 seconds
  of audio): best quality; commercial use allowed.
- **Kokoro** (82M): fast, preset voices. Check its license before selling.
- **Piper:** runs on CPU, light, MIT.
- Not for anything sold: IndexTTS-2 (non-commercial license).

## Where to look

- **Hugging Face:** model cards (read the license), GGUF builds (bartowski,
  unsloth), the UGI leaderboard for uncensored models, LMArena and
  Artificial Analysis for general strength.
- **Kaggle:** a models hub (mostly mirrors like Gemma), datasets, and free
  notebook GPUs (about 30 hours a week per 2026 guides) for jobs too big for
  the PC. Needs Javi's account: agents don't sign up for things.
- **Ollama library and LM Studio's catalog:** the easiest installs on the
  PC.

## Rules that matter for making money

- **Licenses:** check commercial use before selling anything a model made.
- **TikTok** (Creator Rewards: 18+, 10k followers, 100k views in 30 days,
  videos over a minute): fully AI-generated videos don't qualify, and
  unlabeled AI content is penalized.
- **YouTube** (since July 2026): original, AI-assisted videos can earn;
  generic, repetitive, template-made ones can't, and a channel with too many
  loses monetization.
- So: label AI content, and put real creative input in it.
- **Agents make; Javi publishes, signs up and spends.** Bosun's walls don't
  move for this.

## Open decisions for Javi

1. Give Bosun one narrow door to the PC's model server (keel change), or
2. run a separate agent on the PC driven by a local model, so bulk work
   costs no Claude usage at all.

## Sources

- SpecPicks, Qwen 3.6 35B-A3B on an RTX 3060 12GB (updated 2026-10-16)
- NYU Shanghai RITS, Qwen3.8-27B on one consumer GPU
- MindStudio, running GLM 5.3 Flash locally (2026-08-27)
- ModelFit, best models for the RTX 3060 (updated 2026-11-30)
- ToolCenter, UGI leaderboard review (2026-09-20)
- InsiderLLM, local AI video generation (updated 2026-12-02)
- FindSkill, best open-source TTS 2026 (updated 2026-05-15)
- Storrito, TikTok's AI monetization restrictions; TechCrunch, YouTube's AI content rules (2026-07-20)
- AICreditMart, Kaggle free GPU guide 2026
