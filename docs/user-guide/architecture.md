# Architecture Overview

The SolidWorks MCP Server implements an intelligent, multi-layered architecture designed to overcome the limitations of traditional COM-based SolidWorks automation while keeping it reliable.

## High-Level Architecture

```mermaid
flowchart TB
    subgraph "Client Layer"
        Claude["Claude Desktop"]
        Custom["Custom Applications"]  
        Web["Web Interface"]
    end
    
    subgraph "MCP Protocol Layer"
        Transport["JSON-RPC Transport"]
        Protocol["MCP Protocol Handler"]
        Auth["API key check (HTTP only)"]
    end
    
    subgraph "Application Layer"
        Router["Intelligent Router"]
        Tools["Tool Registry"]
        Cache["Response Cache"]
    end
    
    subgraph "Adapter Layer"
        Analyzer["Complexity Analyzer"]
        COM["Direct COM Adapter"]
        VBA["VBA Generator Adapter"]
        Breaker["Circuit Breaker"]
    end
    
    subgraph "SolidWorks Layer"
        SW["SolidWorks Application"]
        API["SolidWorks API"]
        Macros["VBA Execution Engine"]
    end
    
    Claude --> Transport
    Custom --> Transport
    Web --> Transport
    
    Transport --> Protocol
    Protocol --> Auth
    Auth --> Router
    
    Router --> Tools
    Router --> Cache
    Tools --> Analyzer
    
    Analyzer --> COM
    Analyzer --> VBA
    COM --> Breaker
    VBA --> Breaker
    
    Breaker --> SW
    COM --> API
    VBA --> Macros
```

## Implementation Status (April 2026)

| Capability | Status | Notes |
|---|---|---|
| Complexity Analyzer | In progress | Implemented initial analyzer with parameter count, operation profile scoring, and outcome history bias. |
| Intelligent Router | In progress | Implemented runtime COM/VBA routing for selected operations with fallback behavior. |
| Response Cache | In progress | Implemented in-memory TTL cache for selected read-heavy adapter operations. |
| VBA Adapter | In progress | Added VBA route wrapper adapter and factory registration. Current execution still delegates to backing adapter while attaching VBA metadata. |
| HTTP access control | Implemented | Remote and hybrid mode check a bearer key, the `Host` and `Origin` headers and a rate limit. They do not start without a key. |
| Distributed Load Balancing | Future state | Current implementation uses local queue-based pooling, not distributed scheduling. |
| Per-user permissions, OAuth2/JWT | Not implemented | Every client with a key can use every tool. |

For implementation history, see the git log or open GitHub issues.

## Core Components

### 1. Intelligent Router

The core orchestrator that:

- **Route Selection**: Determines optimal execution path based on operation complexity
- **Load Balancing**: Distributes requests across available SolidWorks instances
- **Fallback Management**: Handles failures gracefully with automatic retry strategies
- **Caching**: Stores frequently accessed data to improve performance

### 2. Complexity Analyzer

Advanced analysis engine that examines operations to determine the best execution strategy:

#### Analysis Criteria

- **Parameter Count**: Operations with 13+ parameters typically require VBA
- **Operation Type**: Certain operations (sweeps, lofts) are VBA-preferred
- **Data Complexity**: Large datasets benefit from VBA batch processing
- **Performance History**: Past success/failure rates influence routing decisions

#### Decision Tree

```mermaid
flowchart TD
    A[Tool Request] --> B{Parameter Count}
    B -->|12-or-fewer| C{Operation Type}
    B -->|more-than-12| D[VBA Generator]
    
    C -->|Simple| E[Direct COM]
    C -->|Complex| F{Performance History}
    
    F -->|Good COM History| E
    F -->|Poor COM History| D
    
    E --> G{Success?}
    D --> H{Success?}
    
    G -->|Yes| I[Return Result]
    G -->|No| J[Circuit Breaker]
    
    H -->|Yes| I
    H -->|No| K[Error Handler]
    
    J --> L{Retry Count}
    L -->|retry-remaining| D
    L -->|retry-exhausted| M[Report Failure]
```

### 3. Adapter Architecture

Dual-adapter system providing multiple execution paths:

#### Direct COM Adapter

- **Speed**: Fastest execution for simple operations
- **Reliability**: Direct API access with immediate feedback
- **Limitations**: Parameter count restrictions, complex operation failures
- **Use Cases**: Basic modeling, simple sketches, property queries

#### VBA Generator Adapter  

- **Flexibility**: Handles any operation complexity
- **Reliability**: Robust handling of complex parameter sets
- **Performance**: Optimized batch operations
- **Use Cases**: Complex features, batch processing, advanced operations

### 4. Security Architecture

The server has no security levels and no permissions per tool: whoever can
call it can call every tool, with the rights of the Windows user it runs as.
That includes `execute_macro`, which runs any macro file on the PC, and the
tools that save, export and delete files. What limits a caller:

| Mode | Who can call it | Checks |
|---|---|---|
| Local (default) | The MCP client that started it, over stdio | None. The client's own approval prompts decide what runs. |
| Remote, hybrid | Any program that reaches the port and has the key | Bearer key, `Host` and `Origin` headers, calls per minute |

In remote and hybrid mode:

- **Key.** Set `SOLIDWORKS_MCP_API_KEY` (16 characters or more). Without it the
  server does not start, also on localhost. A request without
  `Authorization: Bearer <key>` gets status 401. `SOLIDWORKS_MCP_API_KEYS` takes
  more keys, separated by commas.
- **Host and origin.** The server answers to its own IP address and to the names
  in `SOLIDWORKS_MCP_ALLOWED_HOSTS`. This keeps web pages in a browser on the
  network from reaching it. Browser apps need `SOLIDWORKS_MCP_ENABLE_CORS=true`
  and their address in `SOLIDWORKS_MCP_CORS_ORIGINS`.
- **Rate limit.** `SOLIDWORKS_MCP_RATE_LIMIT_PER_MINUTE` (60) tool calls per key;
  a call over it returns `rate_limited` and does not run.
- **No encryption.** It is plain HTTP, so the key and the replies can be read on
  the way. Use it on a network you trust, or behind a VPN or a TLS proxy.

To offer less, leave tools out when the server starts:

| Setting | `false` leaves out |
|---|---|
| `SOLIDWORKS_MCP_ENABLE_MACRO_RECORDING` | `execute_macro`, `generate_vba_macro_recorder` |
| `SOLIDWORKS_MCP_ENABLE_DESIGN_TABLES` | The four design table tools |
| `SOLIDWORKS_MCP_ENABLE_ANALYSIS_TOOLS` | `verify_model`, mass, interference, and the simulation, flow and motion tools |

For anything finer, use the tool permissions of your MCP client.

### 5. Connection Management

Current runtime connection handling:

#### Connection Pool

- **Instance Reuse**: Maintains a fixed-size pool of adapters
- **Queue-Based Dispatch**: Uses an `asyncio.Queue` to hand out available adapters
- **Health Monitoring**: Exposes adapter and pool health checks
- **Failure Replacement**: Disconnects failed adapters and attempts to create replacements

This is not currently an autoscaling or distributed scheduling system.

#### Circuit Breaker Pattern

```mermaid
stateDiagram-v2
    [*] --> Closed
    Closed --> Open : Failure threshold reached
    Open --> HalfOpen : Timeout elapsed
    HalfOpen --> Closed : Success
    HalfOpen --> Open : Failure
    
    note right of Closed : Normal operation
    note right of Open : Reject requests
    note right of HalfOpen : Test recovery
```

## Performance Optimizations

### Current Runtime Behavior

#### Async Tool Execution

- MCP tools are implemented as async handlers
- Connection-pool operations use async acquisition and release
- Batch-oriented tools exist for export, file management, template application, macro execution, and automation

#### What Is Not Implemented Yet

- Multi-level runtime caches for results, feature trees, properties, or queries
- TTL or event-driven cache invalidation
- Generic progress streaming across long operations
- Explicit cancellation for in-progress MCP operations
- Queue-backed background workers or autoscaling execution

Planned runtime improvements are tracked in the open GitHub issues.

## Error Handling

### Current Error-Handling Mechanisms

#### Runtime and Adapter Layer

- **Circuit Breaker**: Repeated failures can open the circuit and short-circuit new requests
- **Retry with Backoff**: The connection-pool wrapper retries failed pooled operations with incremental delay
- **Adapter Health Checks**: Adapters and the pool expose health metadata
- **Standardized Results**: Many operations return structured success/error payloads instead of raw exceptions

#### Agent/Prompt Testing Layer

- **RecoverableFailure**: Agent runs can return structured remediation guidance and retry focus
- **SQLite Error Memory**: Prompt-test runs can persist errors and tool events for later review

#### What Is Not Implemented Yet

- A formal, global error taxonomy enforced across the full runtime
- Runtime alerting/notification hooks
- Centralized incident routing or external observability integration
- Rich cancellation-aware recovery for long-running jobs

Planned runtime error/observability work is tracked in the open GitHub issues.

## Monitoring and Observability

### Implemented Today

- Structured application logging
- Adapter and pool health metadata
- Agent-side SQLite logging for runs, tool events, and failure history

### Planned, Not Yet Generalized

- Alerting
- Dashboard-oriented metrics sinks
- Distributed metrics aggregation

These roadmap ideas are tracked in the open GitHub issues.

## Agent Orchestration Add-On

The project includes a lightweight agent orchestration and prompt-testing layer for custom workspace agents:

- Runtime package: `src/solidworks_mcp/agents/`
- Prompt validation harness: `harness.py`
- Typed output schemas: `schemas.py`
- Local error-memory SQLite: `history_db.py`

This layer is intentionally separate from the core MCP server runtime.

It is useful for:

- prompt validation against typed schemas
- testing specialist workspace agents without changing server tools
- storing run history, tool events, and recoverable failures locally

It is not the same thing as the MCP tool runtime itself, and teams can use the server without adopting this layer.

See:

- [Agents and Prompt Testing](../agents/agents-and-testing.md)
- [Agent UI Workflows](../agents/agent-ui-workflows.md)
- [Agent Memory and Recovery](../agents/agent-memory-and-recovery.md)

## Deployment Patterns

### Local Development

- Single instance with mock SolidWorks for testing
- Full debugging and development tool access
- Hot reloading for rapid development

### Enterprise Production

- Load-balanced multiple instances
- Database-backed caching and state management
- Comprehensive monitoring and alerting

### Cloud Deployment

- Containerized instances with orchestration
- Auto-scaling based on demand
- Distributed caching and state management
- Global load balancing and CDN integration

---

!!! info "Next Steps"
    - Learn about [Tools Overview](tools-overview.md) to understand available capabilities
    - Check the [Getting Started Guide](../getting-started/quickstart.md) for practical examples
    - Review the codebase for technical implementation details
