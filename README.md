# Clinical Trial Matching Agent 🔬

An autonomous AI agent that searches, filters, and ranks clinical trials from ClinicalTrials.gov based on patient criteria. Demonstrates production-ready agentic AI architecture with real-time decision-making, tool orchestration, and transparent reasoning.

![Python](https://img.shields.io/badge/python-3.10+-blue.svg)
![Streamlit](https://img.shields.io/badge/streamlit-1.31+-red.svg)
![License](https://img.shields.io/badge/license-MIT-green.svg)

## 🎯 Project Purpose

Built to demonstrate modern agentic AI patterns and healthcare domain expertise. This system autonomously plans and executes multi-step workflows without human intervention - a key capability in production AI systems.

## ✨ Key Features

### Agentic AI Capabilities
- **Autonomous Planning**: Agent decides which tools to use and when
- **Multi-Step Execution**: Search → Filter → Rank → Save (no human in loop)
- **Adaptive Reasoning**: Adjusts strategy based on results
- **Tool Orchestration**: Manages multiple APIs and services independently
- **Transparent Decision-Making**: Real-time activity logging and reasoning display

### Technical Features
- Real-time ClinicalTrials.gov API integration
- Streamlit web interface with live agent activity streaming
- Production logging with audit trails
- Search history and session management
- Professional error handling and timeout management
## 📊 Current Status - Version 0.1

**✅ Implemented:**
- Real ClinicalTrials.gov API integration
- Autonomous agent orchestration
- Real-time UI with activity streaming
- Production logging system
- Search history management
- Real trial contact details (coordinator names, phone, email) from ClinicalTrials.gov, limited to sites in the patient's state
- Trials ranked on verifiable facts (site location relative to the patient, recruiting status) - no invented scores or distances
- State-level fallback when a city search finds nothing (e.g. Denver searches also reach Englewood and Aurora sites)
- MCP server (`mcp_server.py`) exposing trial search, trial details and institution search to any MCP client, including Claude Desktop
- Optional MCP mode in the Streamlit app (sidebar checkbox) that runs the search tools through the MCP server
- Direct ClinicalTrials.gov links in final results (clickable links to each recommended trial)
- Graceful fallback when max iterations reached (agent summarizes partial results instead of failing)
- Institutional research registry — local and national research centers with trial finder links
- Smart location matching — displays the nearest trial site and facility name

**⚠️ Known limitations (placeholders, not yet real):**
- `check_eligibility` only tests age 18-75; it does not read the trial's eligibility criteria
- `save_search_results` reports success but does not store anything
- Ranking uses site location and recruiting status only; it does not judge how well a trial fits the condition (Claude does that from the trial text) or calculate distances

**🔜 v0.2 Planned Features:**
- Real eligibility parsing from trial criteria
- MongoDB persistence for search results
- Email alerts for new trial matches
- Automated monitoring for trial updates
- Distance-based ranking using site coordinates
- Related publications (PubMed / Europe PMC) for each trial

## 🏗️ Architecture
```
┌─────────────────────┐
│   Streamlit UI      │ ← User inputs patient criteria
└──────────┬──────────┘
           │
           ▼
┌─────────────────────────────┐
│  Agent Orchestrator         │
│  (Claude Sonnet 5.5)        │ ← Autonomous decision-making
│  - Tool selection           │
│  - Multi-step planning      │
│  - Adaptive reasoning       │
└─────┬──────────────────────┘
      │
      ├─→ [Tool: search_trials] ────→ ClinicalTrials.gov API      (built-in or MCP server)
      ├─→ [Tool: check_eligibility] → Age check only (placeholder)
      ├─→ [Tool: rank_trials] ──────→ Location + status ordering
      ├─→ [Tool: save_results] ─────→ Placeholder (MongoDB planned)
      ├─→ [Tool: get_details] ──────→ Trial details + real contacts (built-in or MCP server)
      └─→ [Tool: institutions] ─────→ Research Institution Registry (built-in or MCP server)
           │
           ▼
      ┌──────────────┐
      │ Logger       │ ← Audit trails, debugging
      └──────────────┘
```

## 🛠️ Tech Stack

- **AI/LLM**: Anthropic Claude Sonnet 5.5 (with function calling/tool use)
- **Tool protocol**: Model Context Protocol (MCP) via the Python SDK (`mcp`, pinned below v2)
- **Backend**: Python 3.10+
- **Web Framework**: Streamlit
- **APIs**: ClinicalTrials.gov API v2
- **Database**: MongoDB (planned for persistence)
- **Logging**: Python logging with custom audit trails

## 🚀 Quick Start

### Prerequisites
- Python 3.10 or higher
- Anthropic API key ([get one here](https://console.anthropic.com/))

### Installation

1. **Clone the repository**
```bash
git clone https://github.com/ewbaxter/ClinicalTrialAgent.git
cd ClinicalTrialAgent
```

2. **Create virtual environment**
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. **Install dependencies**
```bash
pip install -r requirements.txt
```

4. **Set environment variable**
```bash
# Windows PowerShell
$env:ANTHROPIC_API_KEY="your-api-key-here"

# Linux/Mac
export ANTHROPIC_API_KEY="your-api-key-here"

# Or set in your system environment variables
```

5. **Run the application**
```bash
streamlit run app.py
```

The app will open in your browser at `http://localhost:8501`

## 📖 Usage

1. **Enter Patient Information**
   - Patient ID
   - Age
   - Gender
   - Medical conditions (one per line)
   - Location (city, state)

2. **Run Agent Search**
   - Click "Run Agent Search"
   - Watch the agent autonomously plan and execute the search
   - See real-time reasoning and tool calls

3. **Review Results**
   - Matched clinical trials, ordered by site location and recruiting status
   - Real contact names, phone numbers and emails for each recommended trial (or a note that none is listed)
   - Direct links to each trial on ClinicalTrials.gov (e.g., `https://clinicaltrials.gov/study/NCT03995238`)
   - Agent's decision-making process
   - Search history

4. **Check Logs**
   - Detailed logs saved to `logs/` directory
   - Timestamped audit trails for each search

## 🎬 Demo Workflow

The agent autonomously executes this workflow:

1. **Initial Search**: Searches ClinicalTrials.gov with patient condition
2. **Broadening Strategy**: If needed, tries alternative search terms
3. **Eligibility Filtering**: Age check only for now (placeholder)
4. **Ranking**: Orders by site location relative to the patient, then recruiting status
5. **Trial Details**: Fetches real contact information for each recommended trial
6. **Institutional Resources**: Finds local and national research centers
7. **Result Persistence**: Placeholder - search results are not stored yet

## 📁 Project Structure
```
clinical_trial_agent/
├── agent/
│   ├── __init__.py
│   ├── orchestrator.py        # Core agent logic with tool orchestration
│   ├── mcp_tools.py           # Bridge that lets the orchestrator call the MCP server
│   └── logger.py              # Production logging system
├── data/
│   └── institution_registry.json  # Curated research institution database
├── services/
│   ├── clinicaltrials_api.py  # ClinicalTrials.gov API client
│   └── institution_registry.py # Research institution lookup service
├── logs/                       # Generated log files
├── app.py                      # Streamlit web interface
├── mcp_server.py               # MCP server: search_clinical_trials, get_trial_details, search_institutional_resources
├── clinical_trial_chatbot.py   # Command-line chatbot that talks to the MCP server
├── test_agent.py            # CLI testing script
├── requirements.txt
└── README.md
```

## 🔑 Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `ANTHROPIC_API_KEY` | Yes | Your Anthropic API key for Claude |
| `CLAUDE_MODEL` | No | Claude model ID (default: `claude-sonnet-5-5`) |

## 🧪 Testing

**Test the API integration directly:**
```bash
python services/clinicaltrials_api.py
```

**Test the agent via CLI:**
```bash
python test_agent.py
```

## 🔌 Using the MCP Server

`mcp_server.py` exposes three tools over MCP (stdio): `search_clinical_trials`, `get_trial_details` and `search_institutional_resources`.

**In the Streamlit app:** tick "Use MCP server for search tools" in the sidebar. The agent then runs those tools through the server (the activity log marks them "via MCP server"). If the server cannot start, the app falls back to the built-in tools. Starting the server adds a few seconds to each search.

**From the command line chatbot:**
```bash
python clinical_trial_chatbot.py
```

**With the MCP Inspector:**
```bash
npx @modelcontextprotocol/inspector python mcp_server.py
```

**In Claude Desktop:** add this to `claude_desktop_config.json` while Claude Desktop is fully quit (the app overwrites the file while running), using full paths to your own Python and `mcp_server.py`:
```json
{
  "mcpServers": {
    "clinical-trials": {
      "command": "C:\\path\\to\\ClinicalTrialAgent\\.venv\\Scripts\\python.exe",
      "args": ["C:\\path\\to\\ClinicalTrialAgent\\mcp_server.py"]
    }
  }
}
```
The server writes nothing to standard output except protocol messages, so warnings go to standard error.

## 🏥 Healthcare Domain Context

This project leverages 20+ years of healthcare technology experience to build a practical tool for clinical trial discovery. Key healthcare considerations:

- Patient privacy (no PHI stored)
- Accurate eligibility matching
- Location-based accessibility
- Trial phase understanding
- Regulatory awareness

## 🤝 Contributing

This is a portfolio/demonstration project. Feedback and suggestions welcome via issues.

## 📝 License

MIT License - see LICENSE file for details

## 👤 Author

**Eric Baxter**
- Healthcare Technology Leader with 20+ years experience
- Platform Engineering & AI Integration Specialist
- LinkedIn: [Your LinkedIn]
- GitHub: [@ewbaxter](https://github.com/ewbaxter)

## 🙏 Acknowledgments

- ClinicalTrials.gov for providing free public API access
- Anthropic for Claude API and agentic AI capabilities
- Streamlit for rapid web app development

## 📌 Notes

This is a demonstration project showing agentic AI architecture. While it uses real clinical trial data, it should not be used as medical advice. Always consult healthcare professionals for medical decisions.

---

**Built with ❤️ to demonstrate modern AI agent architecture and healthcare technology expertise**
