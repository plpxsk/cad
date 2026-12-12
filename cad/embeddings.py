from openai import OpenAI

MODEL = "text-embedding-3-small"
DIMENSIONS = 512


def embed(client: OpenAI, inputs: list[list[int]] | list[str]) -> list[list[float]]:
    response = client.embeddings.create(model=MODEL, dimensions=DIMENSIONS, input=inputs)
    return [item.embedding for item in response.data]
