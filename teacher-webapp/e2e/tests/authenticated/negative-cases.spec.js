// @ts-check
const { test, expect } = require('@playwright/test');
const { uniqueClassroomName } = require('../../fixtures/instances');
const { createClassroomWithStudents, openLibrary, cleanupClassrooms, registerClassroomForCleanup } = require('../../fixtures/classroomHelpers');
const { ClassroomListPage } = require('../../pages/ClassroomListPage');
const { ClassroomFormPage } = require('../../pages/ClassroomFormPage');
const { ClassroomDetailPage } = require('../../pages/ClassroomDetailPage');
const { ContentDrawerPage } = require('../../pages/ContentDrawerPage');

test.afterEach(async ({ page }) => {
  await cleanupClassrooms(page);
});

test('TC-TNEG-001 classroom dashboard shows an error when the list fails to load', async ({ page }) => {
  await page.route('**/class', (route) =>
    route.request().method() === 'GET' ? route.fulfill({ status: 500, body: 'error' }) : route.continue()
  );

  await page.goto('/classrooms');

  await expect(page.locator('.MuiAlert-root').getByText(/failed to load classrooms/i)).toBeVisible({ timeout: 10000 });
});

test('TC-TNEG-002 create classroom shows an error when the save request fails', async ({ page }) => {
  await page.route('**/class', (route) =>
    route.request().method() === 'POST' ? route.fulfill({ status: 500, body: JSON.stringify({ message: 'save failed' }) }) : route.continue()
  );

  const classroomListPage = new ClassroomListPage(page);
  const classroomFormPage = new ClassroomFormPage(page);

  await classroomListPage.goto();
  await classroomListPage.openCreate();
  await classroomFormPage.fillName(uniqueClassroomName());
  await classroomFormPage.submit();

  await expect(page.getByText('Request failed with status code 500')).toBeVisible({ timeout: 10000 });
  await expect(classroomFormPage.nameInput).toBeVisible();
});

test('TC-TNEG-003 starting a conference shows an error when the create request fails', async ({ page }) => {
  const classroomListPage = new ClassroomListPage(page);
  const classroomDetailPage = new ClassroomDetailPage(page);
  const { name: classroomName, studentNames } = await createClassroomWithStudents(page, 1);

  await page.route('**/conference/create', (route) => route.fulfill({ status: 500, body: 'error' }));

  await classroomListPage.goto();
  await classroomListPage.viewClassroom(classroomName);
  await classroomDetailPage.editButton.waitFor();
  await classroomDetailPage.toggleStudent(studentNames[0]);
  await classroomDetailPage.startConference();

  await expect(page.getByText(/failed to create conference/i)).toBeVisible({ timeout: 10000 });
  await expect(classroomDetailPage.startConferenceButton).toBeVisible();
});

test('TC-TNEG-004 selecting content shows an error when the audio URL fetch fails', async ({ page }) => {
  await page.route('**/content/sasUrl*', (route) => route.fulfill({ status: 500, body: 'error' }));

  const contentDrawerPage = new ContentDrawerPage(page);
  await openLibrary(page);

  const title = (await contentDrawerPage.firstContentItem().innerText()).trim();
  await contentDrawerPage.playContent(title);

  await expect(page.getByText(/failed to load audio/i)).toBeVisible({ timeout: 10000 });
});

test('TC-TNEG-005 a student already assigned to a classroom cannot be re-added as a duplicate', async ({ page }) => {
  const classroomListPage = new ClassroomListPage(page);
  const classroomFormPage = new ClassroomFormPage(page);
  const classroomDetailPage = new ClassroomDetailPage(page);
  const name = uniqueClassroomName();

  await classroomListPage.goto();
  await classroomListPage.openCreate();
  await classroomFormPage.fillName(name);
  const addedLabel = await classroomFormPage.addFirstAvailableStudent();
  if (!addedLabel) {
    throw new Error('No students registered for the E2E teacher account; seed at least one student fixture to run TC-TNEG-005');
  }
  const studentName = addedLabel.split(' - ')[0];
  await classroomFormPage.submit();
  registerClassroomForCleanup(name);
  await classroomListPage.heading.waitFor();

  await classroomListPage.editClassroom(name);
  await classroomFormPage.nameInput.waitFor();
  await classroomFormPage.studentSearchInput.fill(studentName);
  await expect(page.getByText('No options')).toBeVisible({ timeout: 5000 });
  await page.keyboard.press('Escape');

  await expect(classroomFormPage.nameInput).toBeVisible();
  await classroomFormPage.submit();
  await classroomListPage.heading.waitFor();

  await classroomListPage.viewClassroom(name);
  await classroomDetailPage.editButton.waitFor();
  await expect(classroomDetailPage.studentListItem(studentName)).toHaveCount(1);
});

test('TC-TNEG-006 content library pagination does not issue an extra fetch past the last page', async ({ page }) => {
  const contentDrawerPage = new ContentDrawerPage(page);

  const isContentList = (req) => req.method() === 'GET' && new URL(req.url()).pathname.endsWith('/content');
  const listRequests = [];
  page.on('request', (req) => {
    if (isContentList(req)) listRequests.push(req.url());
  });

  const firstResponse = page.waitForResponse((res) => isContentList(res.request()));
  await openLibrary(page);
  let { pagination } = await (await firstResponse).json();
  expect(pagination.has_more, 'Seed more than one page of content for TC-TNEG-006').toBe(true);

  let pages = 1;
  while (pagination.has_more) {
    expect(pages, 'Content Library exceeded 20 pages').toBeLessThan(20);
    const listResponse = page.waitForResponse((res) => isContentList(res.request()));
    await contentDrawerPage.loadMoreButton.click();
    const response = await listResponse;
    expect(new URL(response.url()).searchParams.get('cursor')).toBe(pagination.next_cursor);
    ({ pagination } = await response.json());
    pages += 1;
  }

  await expect(contentDrawerPage.loadMoreButton).toBeHidden();
  await page.waitForLoadState('networkidle');
  expect(listRequests).toHaveLength(pages);
});
