# Langgraph Slack QA Bot

## Overview

What we're building here is a slack bot that can retrieve answers to questions from a knowledge base, it can reason over information it retrieves and then provide answers to questions asked by a user in a slack workspace. The goal is that this QA bot can be used to answer questions about the database provided with a focus on providing accurate answers in a reasonable amount of tool calls. The agent must be able to recieve messages from a user in Slack, respond in that channel and it must be able to handle multi-turn conversations. On top of that, it must be able to ground its answers with SQLite database context.

The base of this bot is LangGraph, slack's bolt framework and a core SQLite database that gets reasoned over by the agent using SQL queries and tool calls. We'll give this agent specifics of the database we want to reason over but at the same time, the agent should be generalizable and designed to handle any SQLite database.

## Evals

As part of this challenge, there's gonna be a set of eval questions we want to test and optomize for. As we build this agent, we'll use this golden dataset to see how well it performs and continously perform tests to measure if there's any regression as we continue to make changes. Our set of evals is simple and the goal should be to get as many of them right with relatively few tool calls. We'll optomize to reduce the number of tool calls but if there's certain more complex queries that require more tool calls, we'll handle that and won't hyperoptimize for specific requests. Nonetheless, the target for max amount of tool calls is 5 with a preference for 3 or less. 

Evals exist in an eval file (8 of them) that hold information about the question and what the answer must be. We'll use LLM as a judge to ensure evals are met.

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

## Actual Agent Design

The core idea we're going to build by is the fact that this database is way too small for RAG and each of the docs don't need to be chunk or split, we can just retrieve them and reason over their entirety.

### Core Architecture


### Multi Turn Logic


### Tool Calls and Tool Planning

## Slack Behaviour

The agent is designed to live in slack and for this to actually work, we'll be using Slack's bolt framework to handle the core slack logic for us. A lot of the core details are here: https://docs.slack.dev/tools/bolt-python/getting-started. A major focus for this is to make sure the experience is smooth, follow Slack's best practices and make the UI/UX experience as nice as possible.

The agent needs to be able to handle multi-turn conversations and needs to respond in the same channel as the user. We also want to make the agent handle multiple conversations at once and is able to have responses that don't leave the user hanging for too long. We retain short term memory by storing the last set of messages and using LangGraph's checkpointer to store the last set of messages in a conversation. This allows the agent to have more context on what was said prior. For now, this is sufficient and in memory.