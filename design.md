# Langgraph Slack QA Bot

## Overview

What we're building here is a slack bot that can retrieve answers to questions from a knowledge base, it can reason over information it retrieves and then provide answers to questions asked by a user in a slack workspace. The goal is that this QA bot can be used to answer questions about the database provided with a focus on providing accurate answers in a reasonable amount of tool calls. The agent must be able to recieve messages from a user in Slack, respond in that channel and it must be able to handle multi-turn conversations. On top of that, it must be able to ground its answers with SQLite database context.

The base of this bot is LangGraph, slack's bolt framework and a core SQLite database that gets reasoned over by the agent using SQL queries and tool calls. We'll give this agent specifics of the database we want to reason over but at the same time, the agent should be generalizable and designed to handle any SQLite database.

## Evals

As part of this challenge, there's gonna be a set of eval questions we want to test and optomize for. As we build this agent, we'll use this golden dataset to see how well it performs and continously perform tests to measure if there's any regression as we continue to make changes. Our set of evals is simple and the goal should be to get as many of them right with relatively few tool calls. We'll optomize to reduce the number of tool calls but if there's certain more complex queries that require more tool calls, we'll handle that and won't hyperoptimize for specific requests. Nonetheless, the target for max amount of tool calls is 5 with a preference for 3 or less. 

Evals exist in an eval file (8 of them) that hold information about the question and what the answer must be. We'll use LLM as a judge to ensure evals are met.