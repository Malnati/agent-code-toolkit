export interface ExampleInput {
  readonly id: string;
}

export interface ExampleResult {
  readonly id: string;
}

export function handleExample(input: ExampleInput): ExampleResult {
  const id = input.id.trim();
  if (id === "") {
    throw new Error("id obrigatorio");
  }
  return { id };
}
