const { expect } = require('@playwright/test');
const { uniqueClassroomName } = require('./instances');
const { ClassroomListPage } = require('../pages/ClassroomListPage');
const { ClassroomFormPage } = require('../pages/ClassroomFormPage');
const { ContentDrawerPage } = require('../pages/ContentDrawerPage');

const classroomsToCleanup = [];

const isContentList = (req) => req.method() === 'GET' && new URL(req.url()).pathname.endsWith('/content');

async function createClassroomWithStudents(page, count) {
  const classroomListPage = new ClassroomListPage(page);
  const classroomFormPage = new ClassroomFormPage(page);
  const name = uniqueClassroomName();

  await classroomListPage.goto();
  await classroomListPage.openCreate();
  await classroomFormPage.fillName(name);

  const studentNames = [];
  for (let i = 0; i < count; i++) {
    studentNames.push(await classroomFormPage.addFirstAvailableStudent());
  }

  registerClassroomForCleanup(name);
  await classroomFormPage.submit();
  await classroomListPage.heading.waitFor();
  return { name, studentNames };
}

async function cleanupClassrooms(page) {
  const classroomListPage = new ClassroomListPage(page);
  while (classroomsToCleanup.length) {
    const name = classroomsToCleanup[0];
    await classroomListPage.goto();
    if (await classroomListPage.classroomCard(name).count()) {
      await classroomListPage.deleteClassroom(name);
    }
    classroomsToCleanup.shift();
  }
}

function registerClassroomForCleanup(name) {
  classroomsToCleanup.push(name);
}

async function openLibrary(page) {
  const classroomListPage = new ClassroomListPage(page);
  const contentDrawerPage = new ContentDrawerPage(page);
  await classroomListPage.goto();
  const [response] = await Promise.all([
    page.waitForResponse((res) => isContentList(res.request())),
    classroomListPage.playContentButton.click(),
  ]);
  await contentDrawerPage.searchInput.waitFor();
  const body = await response.json();
  expect(body.data.length, 'No content in the library for the E2E tenant; seed at least one content item').toBeGreaterThan(0);
  await expect(contentDrawerPage.firstContentItem()).toBeVisible({ timeout: 10000 });
}

module.exports = {
  createClassroomWithStudents,
  cleanupClassrooms,
  registerClassroomForCleanup,
  openLibrary,
  isContentList,
};
