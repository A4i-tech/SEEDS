const path = require('path');

function authFile(persona) {
  return path.join(__dirname, '..', '..', 'playwright', '.auth', `${persona}.json`);
}

const INSTANCES = {
  local: {
    baseURL: 'http://localhost:3000',
  },
  dev: {
    baseURL: 'https://teacher-webapp-dev.a4i-lab.in',
  },
};

function getInstance(name) {
  const instance = INSTANCES[name];
  if (!instance) {
    throw new Error(`Unknown E2E_INSTANCE "${name}". Known instances: ${Object.keys(INSTANCES).join(', ')}`);
  }
  return instance;
}

const PERSONAS = {
  teacher: { identifier: process.env.E2E_TEACHER_PHONE, password: process.env.E2E_TEACHER_PASSWORD },
};

let classroomCounter = 0;
function uniqueClassroomName() {
  classroomCounter += 1;
  return `E2E Classroom ${Date.now()}-${classroomCounter}`;
}

module.exports = { INSTANCES, getInstance, PERSONAS, authFile, uniqueClassroomName };
