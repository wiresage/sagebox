# Roadmap

What is not done yet. Each item needs something from the maintainer first.

1. **A real model.** A chat about a lab router with a real OpenAI, Anthropic or Copilot key, including a generated view and one change through approval. Until then those paths are tested against mock servers only ([security.md](security.md)).
2. **Sign in with GitHub** for Copilot: an OAuth App or GitHub App registered by the organization. Until then a fine-grained token is pasted into Settings.
3. **Visibility.** A public repository lifts the Actions minute limit and allows branch protection and secret scanning. It first needs a decision on the bundled routeros-skills references (MikroTik's documentation keeps its own copyright) and a look through the git history.
4. **RouterOS access:** MAC-layer connections and RoMON, which WinBox has.
