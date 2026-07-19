# Langgraph Slack QA Bot

## Overview

What we're building here is a slack bot that can retrieve answers to questions from a knowledge base, it can reason over information it retrieves and then provide answers to questions asked by a user in a slack workspace. The goal is that this QA bot can be used to answer questions about the database provided with a focus on providing accurate answers in a reasonable amount of tool calls. The agent must be able to recieve messages from a user in Slack, respond in that channel and it must be able to handle multi-turn conversations. On top of that, it must be able to ground its answers with SQLite database context.

The base of this bot is LangGraph, slack's bolt framework and a core SQLite database that gets reasoned over by the agent using SQL queries and tool calls. We'll give this agent specifics of the database we want to reason over but at the same time, the agent should be generalizable and designed to handle any SQLite database.

We want to build this system with a core divide of retrieval (data) layer, reasoning (orchestration) layer and an interface layer. The goal should be to design it in a way such that each layer is individually testable, abstracted and replaceable. The focus here is that while this is a demo project, it's still easy to scale and maintain independent parts.

## Evals

As part of this challenge, there's gonna be a set of eval questions we want to test and optomize for. As we build this agent, we'll use this golden dataset to see how well it performs and continously perform tests to measure if there's any regression as we continue to make changes. Our set of evals is simple and the goal should be to get as many of them right with relatively few tool calls. We'll optomize to reduce the number of tool calls but if there's certain more complex queries that require more tool calls, we'll handle that and won't hyperoptimize for specific requests. Nonetheless, the target for max amount of tool calls is 5 with a preference for 3 or less. 

Evals exist in an eval file (7 of them) that hold information about the question and what the answer must be. We'll use LLM as a judge to ensure evals are met. We'll use an LLM with low reasoning efforts and grade only the factual correctness of the answer and make sure the answer includes things it must include with a final score of 0.0 to 1.0. As part of the evals, we also track the number of tool calls made.

## Database

The SQLite database is a synthetic B2B startup dataset built around 50 sales/implementation scenarios. We want the agent to have read-only access through this database. Each scenario has 1 customer and 1 implementation with 5 artificats (one per type). Below is some details on the speciifcs of the tables andthe info each table contains.

**Reference data**
- `company_profile` (1) — info on startup which includes mission, ICP, pricing, differentiation
- `products` (4), `competitors` (8), `employees` (23)

**Scenario core** — 50 rows each, all 1:1 linked by `scenario_id`
- `scenarios` — the seed containing industry, region, trigger, pain point
- `customers` — the account
- `implementations` — the deal which includes status, dates, contract value, risks

**Content**
- `artifacts` (250) — free-text docs; 5 types × 50: `competitor_research`, `customer_call`, `internal_communication`, `internal_document`, `support_ticket`

A key detail on how we'll be interacting with the database is that's it's read only and we'll be using structured SQL queries (all of which are cleaned and protected) to return information from the database. The agent can only ask queries that will return read only information. We open the connection with `mode=ro` and `PRAGMA query_only = TRUE`. With the current dataset, we can load entire custoemrs sicne each scenario is one customer and has exactly 5 artifacts per doc. We can get an entire custemer's information and all of their artificats this way.

## Actual Agent Design

The core idea we're going to build by is the fact that this database is small and each of the docs don't need to be chunked or split, we can just retrieve them and reason over their entirety.

### Core Architecture

The agent we want to build is a LangGraph agent and its core model is gpt-5.4 with medium reasoning effort. We give it a limited set of tools that are built around the database and core tasks we think the agent will want to commonly reproduce. We give it flexibility by providing it the ability to run SQL functions in a relatively safer setting. Alongside that, the prompt is a single short prompt that walks the agent through how to use the tools and what reasoning over the database is supposed to look like. The core concept here is a loop with LangGraph where the model chooses tools to call, LangGraph executes them, feeds results back to the model adn then model reasons and executes from there. The multi-turn logic is handled by checkpointer here and thread identity management.

### Tool Calls and Tool Planning

After experimenting a bit and brainstorming, there's a set of tools I've broken this system down into. The core tools are:

1. `search_artifacts`: FTS5 keyword search across all the artifacts. Should take a list of keywords to search across.
2. `get_customer_bundle`: returns a compact bundle of one or more customers and their artifacts
3. `get_customer_evidence`: returns the full evidence for one or more customers and their artifacts
4. `list_customers`: returns a list of customers based on structured attributes
5. `get_artifact`: returns the full text of a single artifact from its id
6. `run_sql`: a guarded single-statement read-only SQL tool for queries

## Slack Behaviour

The agent is designed to live in slack and for this to actually work, we'll be using Slack's bolt framework to handle the core slack logic for us. A lot of the core details are here: https://docs.slack.dev/tools/bolt-python/getting-started. A major focus for this is to make sure the experience is smooth, follow Slack's best practices and make the UI/UX experience as nice as possible.

The agent needs to be able to handle multi-turn conversations and needs to respond in the same channel as the user. We also want to make the agent handle multiple conversations at once and is able to have responses that don't leave the user hanging for too long. We retain short term memory by storing the last set of messages and using LangGraph's checkpointer to store the last set of messages in a conversation. This allows the agent to have more context on what was said prior. For now, this is sufficient and in memory.

For conversation management, each slack thread is treated as a conversation and we use the `thread_ts` to map to the LangGraph `thread_id`. As soon as the user makes a request, the agent acks and then starts processing. We should give the user updates every once in a while when we can. We'll make thinking acknowledgements and then run the agent in the background.

We need to make sure Slack is being integrated in a secure way. Every inbound request must be verified. Tool auth is always server side. We don't expose a public URL so a decent amount of potential attack vectors are mitigated.

## Limitations

Memory is local and short term. We pass forward entire previous conversations in lieu of proper memory. Furthermore, there will be issues with SQL resource controls due to how SQLite + our code handles locking here. There's also limitations with the in memory system we're using because we can execute multiple messages in the same thread at once and it can cause issues with the memory system.
