const crypto = require("crypto");
const Minio = require("minio");
const { BlobServiceClient } = require("@azure/storage-blob");

const CONTAINER = "storage-test";

function azureBackend(connectionString) {
  const client = BlobServiceClient.fromConnectionString(connectionString);
  return {
    env: {
      STORAGE_BACKEND: "azure",
      AZURE_STORAGE_CONNECTION_STRING: connectionString,
    },
    put: (name, data) => client.getContainerClient(CONTAINER).getBlockBlobClient(name).upload(data, data.length),
  };
}

function s3Backend() {
  const endpoint = new URL(process.env.STORAGE_TEST_S3_ENDPOINT_URL);
  const client = new Minio.Client({
    endPoint: endpoint.hostname,
    port: Number(endpoint.port),
    useSSL: endpoint.protocol === "https:",
    accessKey: process.env.STORAGE_TEST_S3_ACCESS_KEY_ID,
    secretKey: process.env.STORAGE_TEST_S3_SECRET_ACCESS_KEY,
    region: "us-east-1",
  });
  return {
    env: {
      STORAGE_BACKEND: "s3",
      S3_ENDPOINT_URL: process.env.STORAGE_TEST_S3_ENDPOINT_URL,
      S3_ACCESS_KEY_ID: process.env.STORAGE_TEST_S3_ACCESS_KEY_ID,
      S3_SECRET_ACCESS_KEY: process.env.STORAGE_TEST_S3_SECRET_ACCESS_KEY,
    },
    put: (name, data) => client.putObject(CONTAINER, name, data),
  };
}

const BACKENDS = [
  ["azure", ["STORAGE_TEST_AZURE_CONNECTION_STRING"], () => azureBackend(process.env.STORAGE_TEST_AZURE_CONNECTION_STRING)],
  [
    "s3",
    ["STORAGE_TEST_S3_ENDPOINT_URL", "STORAGE_TEST_S3_ACCESS_KEY_ID", "STORAGE_TEST_S3_SECRET_ACCESS_KEY"],
    s3Backend,
  ],
];

describe.each(BACKENDS)("getBlobData contract: %s", (name, requiredEnv, makeBackend) => {
  if (requiredEnv.some((key) => !process.env[key])) {
    (process.env.CI ? it : it.skip)("has its test environment", () => {
      throw new Error(`Set ${requiredEnv.join(", ")} to run the ${name} contract test.`);
    });
    return;
  }

  const saved = { ...process.env };
  let backend;
  let getBlobData;

  beforeAll(() => {
    backend = makeBackend();
    Object.assign(process.env, backend.env);
    jest.isolateModules(() => {
      ({ getBlobData } = require("../../src/services/blobStorage"));
    });
  });

  afterAll(() => {
    process.env = saved;
  });

  it("returns the bytes that were stored", async () => {
    const data = crypto.randomBytes(100000);
    const blobName = `25/${crypto.randomUUID()}.wav`;
    await backend.put(blobName, data);
    const result = await getBlobData(CONTAINER, blobName);
    expect(Buffer.compare(result, data)).toBe(0);
  });

  it("returns an empty buffer for an empty blob", async () => {
    const blobName = `empty-${crypto.randomUUID()}.wav`;
    await backend.put(blobName, Buffer.alloc(0));
    expect((await getBlobData(CONTAINER, blobName)).length).toBe(0);
  });

  it("rejects for a missing blob", async () => {
    await expect(getBlobData(CONTAINER, `missing-${crypto.randomUUID()}.wav`)).rejects.toThrow();
  });
});
