require("dotenv").config();
const logger = require("../logger");
const { DefaultAzureCredential } = require("@azure/identity");
const { BlobServiceClient, StorageSharedKeyCredential } = require("@azure/storage-blob");
const Minio = require("minio");

const S3_REQUIRED = ["S3_ENDPOINT_URL", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY"];
const S3_PART_SIZE = 16 * 1024 * 1024;

function azureReader() {
  const connectionString = process.env.AZURE_STORAGE_CONNECTION_STRING;
  const accountName = process.env.AZURE_STORAGE_ACCOUNT_NAME;
  const accountKey = process.env.AZURE_STORAGE_ACCOUNT_KEY;
  let client;
  if (connectionString) {
    client = BlobServiceClient.fromConnectionString(connectionString);
  } else if (!accountName) {
    throw new Error(
      "Azure Storage is not configured. Set AZURE_STORAGE_CONNECTION_STRING, or set AZURE_STORAGE_ACCOUNT_NAME."
    );
  } else {
    let credential;
    if (accountKey) {
      logger.info("Using Azure Storage account key for authentication.");
      credential = new StorageSharedKeyCredential(accountName, accountKey);
    } else {
      credential = new DefaultAzureCredential();
    }
    client = new BlobServiceClient(`https://${accountName}.blob.core.windows.net`, credential);
  }
  return async (containerName, blobName) => {
    const blobClient = client.getContainerClient(containerName).getBlobClient(blobName);
    const response = await blobClient.download();
    const chunks = [];
    for await (const chunk of response.readableStreamBody) {
      chunks.push(chunk);
    }
    return Buffer.concat(chunks);
  };
}

function s3Reader() {
  const missing = S3_REQUIRED.filter((name) => !process.env[name]);
  if (missing.length > 0) {
    throw new Error(
      `STORAGE_BACKEND=s3 needs these settings: ${missing.join(", ")}. Set each one to a non-empty value.`
    );
  }
  const endpoint = new URL(process.env.S3_ENDPOINT_URL);
  const client = new Minio.Client({
    endPoint: endpoint.hostname,
    port: endpoint.port ? Number(endpoint.port) : undefined,
    useSSL: endpoint.protocol === "https:",
    accessKey: process.env.S3_ACCESS_KEY_ID,
    secretKey: process.env.S3_SECRET_ACCESS_KEY,
    region: process.env.S3_REGION || "us-east-1",
    partSize: S3_PART_SIZE,
  });
  return async (containerName, blobName) => {
    const stream = await client.getObject(containerName, blobName);
    const chunks = [];
    for await (const chunk of stream) {
      chunks.push(chunk);
    }
    return Buffer.concat(chunks);
  };
}

const READERS = { azure: azureReader, s3: s3Reader };
const backend = process.env.STORAGE_BACKEND || "azure";
if (!Object.hasOwn(READERS, backend)) {
  throw new Error(
    `STORAGE_BACKEND is "${backend}". Allowed values are "azure" and "s3". Set STORAGE_BACKEND to one of them, or remove it to use "azure".`
  );
}

const getBlobData = READERS[backend]();

module.exports = { getBlobData };
