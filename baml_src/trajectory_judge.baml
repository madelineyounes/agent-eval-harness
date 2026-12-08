class TrajectoryGrade {
  score float @assert(score_range, {{ this >= 0 and this <= 1 }})
  reason string @description("Briefly explain the score using the evidence and the rubric.")
}

function GradeTrajectoryV1(rubric: string, evidence: string) -> TrajectoryGrade {
  client "openai-responses/gpt-5-mini"
  prompt #"
    {{ _.role("system") }}
    {{ rubric }}

    {{ ctx.output_format }}

    {{ _.role("user") }}
    {{ evidence }}
  "#
}
