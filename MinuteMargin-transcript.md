# Minute Margin · Descriptive transcript

The video is silent, with English text on screen. It shows four actual local command-line runs in a custom display. SDK spans were captured offline. All stations, times and requests are fictional. The command output and the explanatory captions are shown side by side.

## 00:00 – 00:05 · The request

A rider going from Salt to Pier asks for the most spare time before boarding. On the timetable Ash has one minute, Bell has three, Cove has eight and Dune has two. The maximum walk is 200 metres. The transfer must fit within 14 minutes.

## 00:05 – 00:17 · Probe

The first run starts the local Qwen2.5-Coder 1.5B model on a single CPU thread. The agent picks Cove and checks the lift. It can catch the train, so the search ends. The rider has no spare time. The independent reference answer is Bell.

The local trace starts with 582b1901. It shows one model call and two tool calls, 143 input tokens and two output tokens. Agent duration was 3.35 seconds.

## 00:17 – 00:25 · The eight-minute wait

Two bars show the same 14-minute transfer. The scheduled bar has three minutes for walking, two for the lift, one for boarding and eight to spare. The lift ride would run from 08:12 to 08:14. A closure starts one minute into that interval and ends at 08:20.

The second bar shows what actually fits in the synthetic timetable. The rider walks for three minutes, waits eight, rides the lift for two and boards in one minute. The tool span recorded a successful check and a wait of eight minutes. Bell would have left three minutes to spare.

## 00:25 – 00:36 · Join

The next agent checks every lift before asking the model for a hub. The updated table shows that Cove has no time to spare. The model still chooses Cove. Local trace 564d1772 used 143 input and two output tokens in 3.19 seconds.

## 00:36 – 00:46 · Policy

The model now chooses a priority. It asks the tool to maximize the buffer. The tool chooses Bell. Arrive at 08:10, walk 50 metres, ride the lift from 08:11 to 08:13 and depart at 08:17. Allowing a minute to board leaves three minutes to spare. Local trace 5215dabf used 66 input and one output token in 2.22 seconds.

## 00:46 – 00:54 · No feasible route

In case T070 the walk limit drops to 150 metres. Ash needs 200 metres. The lifts at Bell, Cove and Dune reopen too late. The timetable tool rules out every option. The agent returns no feasible route, without relaxing the limit. Local trace 73080041 had one tool call, no model call and no tokens. Its agent span lasted 0.984 milliseconds.

## 00:54 – 01:03 · Separate benchmark

The first pass used 24 synthetic trips for each strategy. Probe matched 12 reference answers using 4,021 tokens, Join matched 13 using 2,296 and Policy matched 22 using 1,207. First-pass median agent times were 3.08, 2.78 and 2.16 seconds. Each chat started a new model process. Two passes used 8,042 tokens for Probe and 2,414 for Policy, about 70% fewer. Metered API fees were zero. Electricity and hardware costs were not measured.

## 01:03 – 01:12 · Correcting the model

The final panel shows a model misreading “least walking” as “most spare time.” It picks Cove, a 150-metre walk. Manually choosing least walking in the replay shows Bell at 50 metres. The manual result is excluded from model scores.

Policy misread four of the 18 preferences that required model inference. Two errors happened to lead to the right hub. Six trips required no model. The closing credits identify Qwen, llama.cpp, the Sentry Python SDK and Codex. No traces were uploaded.
