// @ts-check
const { test, expect } = require('@playwright/test');
const { createClassroomWithStudents, cleanupClassrooms } = require('../../fixtures/classroomHelpers');
const { ClassroomListPage } = require('../../pages/ClassroomListPage');
const { ClassroomDetailPage } = require('../../pages/ClassroomDetailPage');

test.describe.configure({ mode: 'serial' });

test.afterEach(async ({ page }) => {
  await cleanupClassrooms(page);
});

test('TC-TCONF-001 selecting a single student for conference marks it selected', async ({ page }) => {
  const classroomListPage = new ClassroomListPage(page);
  const classroomDetailPage = new ClassroomDetailPage(page);
  const { name, studentNames } = await createClassroomWithStudents(page, 1);

  await classroomListPage.viewClassroom(name);
  await classroomDetailPage.editButton.waitFor();

  await expect(classroomDetailPage.studentCheckbox(studentNames[0])).not.toBeChecked();
  await classroomDetailPage.toggleStudent(studentNames[0]);
  await expect(classroomDetailPage.studentCheckbox(studentNames[0])).toBeChecked();
});

test('TC-TCONF-002 selecting multiple students for conference marks all selected', async ({ page }) => {
  const classroomListPage = new ClassroomListPage(page);
  const classroomDetailPage = new ClassroomDetailPage(page);
  const { name, studentNames } = await createClassroomWithStudents(page, 2);

  await classroomListPage.viewClassroom(name);
  await classroomDetailPage.editButton.waitFor();

  for (const studentName of studentNames) {
    await classroomDetailPage.toggleStudent(studentName);
  }
  for (const studentName of studentNames) {
    await expect(classroomDetailPage.studentCheckbox(studentName)).toBeChecked();
  }
});

test('TC-TCONF-003 Start Conference button is disabled until a student is selected', async ({ page }) => {
  const classroomListPage = new ClassroomListPage(page);
  const classroomDetailPage = new ClassroomDetailPage(page);
  const { name, studentNames } = await createClassroomWithStudents(page, 1);

  await classroomListPage.viewClassroom(name);
  await classroomDetailPage.editButton.waitFor();

  await expect(classroomDetailPage.startConferenceButton).toBeDisabled();
  await classroomDetailPage.toggleStudent(studentNames[0]);
  await expect(classroomDetailPage.startConferenceButton).toBeEnabled();
});

test('TC-TCONF-START Start Conference creates a conference on the real backend and opens the call screen without starting the call', async ({ page }) => {
  const classroomListPage = new ClassroomListPage(page);
  const classroomDetailPage = new ClassroomDetailPage(page);
  const { name, studentNames } = await createClassroomWithStudents(page, 1);

  await classroomListPage.viewClassroom(name);
  await classroomDetailPage.editButton.waitFor();

  await classroomDetailPage.toggleStudent(studentNames[0]);
  const createResponse = page.waitForResponse(
    (res) => res.request().method() === 'POST' && new URL(res.url()).pathname.endsWith('/conference/create')
  );

  try {
    await classroomDetailPage.startConference();
    const response = await createResponse;
    expect(response.ok(), `POST /conference/create returned ${response.status()}`).toBe(true);
    const conference = await response.json();
    expect(conference.id, 'conference id missing').toMatch(/\S/);
    await expect(classroomDetailPage.callScreenHeading).toBeVisible({ timeout: 15000 });
    await expect(classroomDetailPage.endConferenceButton).toBeVisible();
  } finally {
    if (await classroomDetailPage.endConferenceButton.isVisible()) {
      await classroomDetailPage.endConferenceButton.click();
    }
  }
});
