const S3_ENV = {
  STORAGE_BACKEND: "s3",
  S3_ENDPOINT_URL: "http://127.0.0.1:9000",
  S3_ACCESS_KEY_ID: "key",
  S3_SECRET_ACCESS_KEY: "secret",
};

function load(env) {
  const saved = { ...process.env };
  delete process.env.STORAGE_BACKEND;
  Object.assign(process.env, env);
  try {
    let loaded;
    jest.isolateModules(() => {
      loaded = require("../../src/services/blobStorage");
    });
    return loaded;
  } finally {
    process.env = saved;
  }
}

describe("storage backend settings", () => {
  it("defaults to azure when STORAGE_BACKEND is unset", () => {
    expect(typeof load({}).getBlobData).toBe("function");
  });

  it("builds the s3 reader without Azure settings", () => {
    const saved = process.env.AZURE_STORAGE_ACCOUNT_NAME;
    delete process.env.AZURE_STORAGE_ACCOUNT_NAME;
    try {
      expect(typeof load(S3_ENV).getBlobData).toBe("function");
    } finally {
      process.env.AZURE_STORAGE_ACCOUNT_NAME = saved;
    }
  });

  it.each(["S3", "gcs", "constructor", "toString"])("fails at load when STORAGE_BACKEND is %s", (value) => {
    expect(() => load({ STORAGE_BACKEND: value })).toThrow(
      `STORAGE_BACKEND is "${value}". Allowed values are "azure" and "s3".`
    );
  });

  it("names every missing s3 setting and counts empty as unset", () => {
    expect(() => load({ STORAGE_BACKEND: "s3", S3_ENDPOINT_URL: "" })).toThrow(
      "S3_ENDPOINT_URL, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY"
    );
  });

  it("names only the missing s3 setting", () => {
    expect(() => load({ ...S3_ENV, S3_SECRET_ACCESS_KEY: "" })).toThrow(/settings: S3_SECRET_ACCESS_KEY\./);
  });
});
