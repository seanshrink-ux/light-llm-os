# light-llm-os (v0.1.0-alpha)

**light-llm-os** is a lightweight, local-first LLM Operating System designed for constrained hardware (e.g., Apple M1 8GB). It focuses on stability, memory management (OOM resilience), and low-latency interaction.

## Core Features
- **Deterministic Inference**: Optimized memory usage for 8B/Mini models.
- **OOM Protection**: Proactive monitoring and graceful failure modes.
- **Unified Gateway**: Simple API bridge for various LLM engines.
- **Web UI**: Real-time status dashboard and model controller.

## Quick Start
1. Ensure you have Python 3.9+ and a local LLM engine (e.g., llama.cpp).
2. Configure your paths in `configs/`.
3. Run `./start_dashboard.command` to begin.

## Project Structure
- `engines/`: Backend engine integration and compilers.
- `scripts/`: Development, testing, and lifecycle management scripts.
- `web/`: Frontend dashboard and monitoring UI.
- `configs/`: System and model configuration files.

## License
MIT License
