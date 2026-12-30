# AiiDA AI Assistant — Natural Language Interface Using Multi-Agent AI

An LLM-powered, multi-agent AI assistant designed to simplify interactions with **[AiiDA](https://www.aiida.net/)** (Automated Interactive Infrastructure and Database for Computational Science). The system enables users to interact with scientific workflows through natural language, combining LLM-based reasoning, Retrieval-Augmented Generation (RAG), and specialized agents.

The goal is to make computational science workflows more accessible by reducing the need for users to manually navigate complex APIs, workflow configurations, and scientific documentation.

## Overview

AiiDA is a powerful workflow management system used in computational science to automate calculations, track provenance, and manage scientific data. However, interacting with its ecosystem often requires familiarity with Python APIs, WorkChains, calculation parameters, and process management.

This project explores a natural language interface that allows users to describe scientific tasks in plain English. An orchestrator interprets the request and routes it to the appropriate specialized agent, which uses LLM reasoning and contextual retrieval to generate relevant responses or interact with available tools.

## Key Features

- **Multi-Agent Architecture:** An orchestrator routes user requests to specialized agents based on their intent.
- **RAG-Based Knowledge Retrieval:** Retrieves relevant information from scientific documentation and domain-specific knowledge using vector embeddings.
- **Scientific Workflow Assistance:** Supports natural language queries related to AiiDA workflows and computational calculations.
- **Diagnostic Assistance:** Uses retrieved error patterns and calculation context to explain scientific workflow failures and suggest possible solutions.
- **MCP Integration:** Explores Model Context Protocol (MCP) for structured communication between AI agents and external tools.
- **Context-Aware Responses:** Combines user queries, retrieved knowledge, and model-generated responses to provide domain-specific assistance.

## System Architecture

The system follows a modular architecture consisting of an orchestrator, specialized agents, an LLM layer, a retrieval pipeline, and a tool integration layer.

### 1. Orchestrator Agent
- Understands and classifies incoming natural language requests.
- Identifies the appropriate agent based on the request.
- Coordinates task execution and response generation.

### 2. Specialized Agents

| Agent | Responsibility |
|---|---|
| Workflow Agent | Assists with AiiDA workflow-related requests. |
| Analysis Agent | Handles scientific data and calculation queries. |
| Diagnostic Agent | Analyzes calculation failures and retrieves relevant error information. |
| General Agent | Handles general questions and requests outside specialized workflows. |

### 3. RAG Knowledge Pipeline

The retrieval pipeline grounds LLM responses in relevant scientific information.

1. Converts user queries into vector embeddings using Sentence Transformers.
2. Searches relevant documents and knowledge chunks.
3. Retrieves contextually similar information from ChromaDB.
4. Passes the retrieved context to the appropriate agent.
5. Generates a context-aware response using an LLM.

### 4. MCP Tool Integration

The project explores MCP-based communication for connecting agents with AiiDA-related tools.

The tool layer is designed to support structured operations such as:
- Workflow submission and execution.
- Calculation status monitoring.
- Scientific node and provenance queries.
- Retrieval of calculation outputs and error information.

The current demonstration uses sample data from a mock AiiDA environment for testing tool interactions without requiring a live AiiDA installation.

## Technology Stack

| Category | Technologies |
|---|---|
| Programming Language | Python |
| LLMs | Ollama, Hugging Face Transformers |
| AI Architecture | Multi-Agent Systems, Prompt Engineering |
| Retrieval | RAG, Sentence Transformers |
| Vector Database | ChromaDB |
| Tool Integration | Model Context Protocol (MCP), FastMCP |
| Validation | Pydantic |
| Scientific Computing | AiiDA, NumPy, Pandas |
| Interface | FastAPI web chat, Rich CLI |

## Project Structure

```text
Aiida_Project_Demo/
├── api/          FastAPI server: streams answers, stores conversations, confirms submissions
├── frontend/     Chat page (HTML, CSS and JavaScript, no build step)
├── agents/       Orchestrator and the four specialized agents
├── llm/          Ollama client
├── rag/          Knowledge base, exit codes, hybrid search
├── tools/        Tool registry and the mock AiiDA environment
├── config/       Settings and prompts
├── tests/
└── main.py       Terminal version
```

## Getting Started

### Prerequisites

- Python 3.10+
- Git
- Ollama (for local LLM inference)
- A compatible locally available language model

### 1. Clone the Repository

```bash
git clone https://github.com/ShivamRajSri/Aiida_Project_Demo.git

cd Aiida_Project_Demo
```

### 2. Create a Virtual Environment

```bash
python -m venv venv
```

Activate the environment:

**Windows:**
```bash
venv\Scripts\activate
```

**Linux / macOS:**
```bash
source venv/bin/activate
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Ollama

```bash
ollama pull mistral
ollama serve
```

Without Ollama, documentation questions return the closest passages instead of a written answer.
Everything else still works.

### 5. Download the Official Documentation (once)

```bash
python -m rag.fetch_docs
```

### 6. Run the Assistant

```bash
python -m api.server
```

Open http://127.0.0.1:8000. The first start builds the search index, which takes one to two minutes.
Do not open `frontend/index.html` directly: the page needs the FastAPI server.

For the terminal version, run `python main.py`.

### Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `AIIDA_LLM_MODEL` | `mistral` | Any Ollama model. A smaller one is faster on a CPU |
| `AIIDA_LLM_NUM_GPU` | unset | `0` forces the CPU |
| `AIIDA_OLLAMA_HOST` | `http://127.0.0.1:11434` | Ollama address |
| `AIIDA_DATA_DIR` | `data` | Search index and conversations |

### Tests

```bash
python -m pytest
```

## Example Use Cases

**Scientific Workflow Assistance**

```text
User: Help me set up a Quantum ESPRESSO calculation.
```

The orchestrator identifies the workflow-related intent and routes the request to the appropriate agent.

**Calculation Failure Diagnosis**

```text
User: Why did my Quantum ESPRESSO calculation fail?
```

The diagnostic agent uses calculation context and retrieved error information to explain potential causes and suggest possible fixes.

**Scientific Knowledge Retrieval**

```text
User: What is ecutwfc in Quantum ESPRESSO?
```

The retrieval pipeline searches relevant scientific documentation and provides contextual information to the LLM.

## Future Improvements

- Expand specialized agents for configuration, workflow execution, analysis, and diagnostics.
- Improve MCP integration with live AiiDA instances.
- Extend the RAG knowledge base with AiiDA documentation, Quantum ESPRESSO documentation, and scientific error patterns.
- Introduce confidence-based response validation and fallback mechanisms.
- Improve multi-turn conversational context and agent communication.
- Add comprehensive testing and evaluation for scientific query accuracy.

## Project Motivation

The long-term vision is to bridge the gap between advanced computational science tools and natural language interaction.

By combining LLMs, multi-agent systems, RAG, and structured tool integration, this project aims to make scientific workflow management more accessible while maintaining reliability, reproducibility, and control over computational operations.

## Author

**Shivam Raj Srivastav**

- GitHub: [ShivamRajSri](https://github.com/ShivamRajSri)
- LinkedIn: [Shivam Raj Srivastav](https://www.linkedin.com/in/shivam-raj-srivastav-bba97a283)

---

*Built as an exploration of LLM-powered scientific workflow automation within the AiiDA ecosystem.*
